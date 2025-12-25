"""Subscription and payment endpoints"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.subscription import SubscriptionPlan, UserSubscription, Payment, PaymentStatus, SubscriptionStatus
from app.services.payment_simulator import PaymentSimulator, PaymentValidator
from datetime import datetime, timedelta
from typing import List

router = APIRouter()

class SubscriptionPlanResponse(BaseModel):
    id: int
    name: str
    description: str
    price: int
    duration_days: int
    features: List[str]
    max_mcqs_per_day: int
    max_tests_per_month: int
    analytics_enabled: bool
    priority_support: bool
    is_active: bool

class PurchaseRequest(BaseModel):
    plan_id: int
    payment_method: str = "stripe"

@router.get("/plans", response_model=List[SubscriptionPlanResponse])
async def get_subscription_plans(db: Session = Depends(get_db)):
    """Get all active subscription plans"""
    # Use raw SQL to avoid enum issues
    result = db.execute(text("""
        SELECT id, name, description, price, duration_days, 
               features, max_mcqs_per_day, max_tests_per_month, 
               analytics_enabled, priority_support, is_active
        FROM subscription_plans 
        WHERE is_active = 1
    """))
    plans_data = result.fetchall()
    
    return [
        SubscriptionPlanResponse(
            id=row[0],
            name=row[1],
            description=row[2] or "Complete exam preparation package",
            price=int(row[3]),
            duration_days=row[4],
            features=eval(row[5]) if row[5] else ["Access to MCQ database", "Performance analytics", "Study materials"],
            max_mcqs_per_day=row[6] or 50,
            max_tests_per_month=row[7] or 10,
            analytics_enabled=bool(row[8]),
            priority_support=bool(row[9]),
            is_active=bool(row[10])
        )
        for row in plans_data
    ]

@router.post("/purchase")
async def purchase_subscription(
    request: PurchaseRequest,
    current_user: User = Depends(get_current_user), 
    db: Session = Depends(get_db)
):
    """Purchase a subscription plan"""
    # Get the subscription plan using raw SQL to avoid enum issues
    result = db.execute(text("""
        SELECT id, name, price, duration_days, is_active
        FROM subscription_plans 
        WHERE id = :plan_id
    """), {"plan_id": request.plan_id})
    plan_row = result.fetchone()
    
    if not plan_row:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    
    if not plan_row[4]:  # is_active column
        raise HTTPException(status_code=400, detail="Subscription plan is not available")
    
    plan_id, plan_name, plan_price, plan_duration_days, _ = plan_row
    
    # Check if user already has an active subscription using actual database schema
    active_check = db.execute(text("""
        SELECT id FROM user_subscriptions 
        WHERE user_id = :user_id 
        AND status = 'active' 
        AND expires_at > :current_date
    """), {"user_id": current_user.id, "current_date": datetime.utcnow()})
    
    if active_check.fetchone():
        raise HTTPException(status_code=400, detail="User already has an active subscription")
    
    # Handle free plans vs paid plans differently
    is_free_plan = float(plan_price) == 0.0
    payment_result = None
    
    if is_free_plan:
        # Free plan - no payment processing needed
        payment_result = {
            "success": True,
            "status": "completed",
            "transaction_id": f"free_{current_user.id}_{plan_id}_{int(datetime.utcnow().timestamp())}",
            "amount": 0.0,
            "currency": "INR",
            "payment_method": "free",
            "gateway_response": {
                "message": "Free plan activated successfully",
                "processed_at": datetime.utcnow().isoformat()
            }
        }
    else:
        # Paid plan - validate and process payment
        amount_valid, amount_msg = PaymentValidator.validate_amount(float(plan_price))
        if not amount_valid:
            raise HTTPException(status_code=400, detail=amount_msg)
        
        method_valid, method_msg = PaymentValidator.validate_payment_method(request.payment_method)
        if not method_valid:
            raise HTTPException(status_code=400, detail=method_msg)
        
        user_valid, user_msg = PaymentValidator.validate_user_eligibility(current_user.id, float(plan_price))
        if not user_valid:
            raise HTTPException(status_code=400, detail=user_msg)
        
        # Process payment through simulator
        payment_result = PaymentSimulator.simulate_payment(
            amount=float(plan_price),
            method=request.payment_method,
            user_id=current_user.id
        )
        
        if not payment_result["success"]:
            # Payment failed
            raise HTTPException(
                status_code=400, 
                detail=f"Payment failed: {payment_result['gateway_response']['message']}"
            )
    
    # Payment successful, create subscription
    start_date = datetime.utcnow()
    expires_date = start_date + timedelta(days=plan_duration_days)
    
    # Get the category ID from the plan
    category_result = db.execute(text("SELECT category_id FROM subscription_plans WHERE id = :plan_id"), {"plan_id": plan_id})
    category_row = category_result.fetchone()
    category_id = category_row[0] if category_row else 1  # Default to category 1 if not found
    
    subscription_insert = db.execute(text("""
        INSERT INTO user_subscriptions (user_id, category_id, plan_id, status, started_at, expires_at, test_attempts_used, chatbot_queries_used, auto_renew, created_at, updated_at)
        VALUES (:user_id, :category_id, :plan_id, 'active', :started_at, :expires_at, 0, 0, 0, :created_at, :updated_at)
    """), {
        "user_id": current_user.id,
        "category_id": category_id,
        "plan_id": plan_id,
        "started_at": start_date,
        "expires_at": expires_date,
        "created_at": start_date,
        "updated_at": start_date
    })
    
    # Get the subscription ID
    subscription_id_result = db.execute(text("SELECT last_insert_rowid()"))
    subscription_id = subscription_id_result.fetchone()[0]
    
    # Create payment record using payment simulator results
    payment_insert = db.execute(text("""
        INSERT INTO payments (user_id, subscription_id, amount, currency, payment_method, status, transaction_id, gateway_response, created_at, updated_at)
        VALUES (:user_id, :subscription_id, :amount, :currency, :payment_method, :status, :transaction_id, :gateway_response, :created_at, :updated_at)
    """), {
        "user_id": current_user.id,
        "subscription_id": subscription_id,
        "amount": payment_result["amount"],
        "currency": payment_result["currency"],
        "payment_method": payment_result["payment_method"],
        "status": payment_result["status"],
        "transaction_id": payment_result["transaction_id"],
        "gateway_response": str(payment_result["gateway_response"]),
        "created_at": start_date,
        "updated_at": start_date
    })
    
    # Get the payment ID
    payment_id_result = db.execute(text("SELECT last_insert_rowid()"))
    payment_id = payment_id_result.fetchone()[0]
    
    db.commit()
    
    return {
        "success": True,
        "message": "Subscription purchased successfully",
        "subscription": {
            "id": subscription_id,
            "plan_name": plan_name,
            "start_date": start_date.isoformat(),
            "end_date": expires_date.isoformat(),
            "status": "active"
        },
        "payment": {
            "id": payment_id,
            "amount": payment_result["amount"],
            "status": payment_result["status"],
            "transaction_id": payment_result["transaction_id"],
            "gateway_fee": payment_result["gateway_response"].get("gateway_fee", 0)
        }
    }
