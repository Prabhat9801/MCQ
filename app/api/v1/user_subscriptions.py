"""
User subscription management endpoints
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from datetime import datetime
from typing import List, Optional

router = APIRouter()

class UserSubscriptionResponse(BaseModel):
    id: int
    plan_id: int
    plan_name: str
    plan_description: str
    category_name: str
    status: str
    started_at: str
    expires_at: str
    days_remaining: int
    is_expired: bool
    test_attempts_used: int
    chatbot_queries_used: int
    auto_renew: bool

class SubscriptionUsageResponse(BaseModel):
    subscription_id: int
    plan_name: str
    max_mcqs_per_day: int
    max_tests_per_month: int
    mcqs_used_today: int
    tests_taken_this_month: int
    analytics_enabled: bool
    priority_support: bool

class CategoryAccessResponse(BaseModel):
    category_id: int
    category_name: str
    category_description: str
    subscription_status: str
    expires_at: Optional[str]
    days_remaining: Optional[int]
    subjects_count: int
    test_series_count: int
    upcoming_live_tests: int

@router.get("/my-subscriptions", response_model=List[UserSubscriptionResponse])
async def get_user_subscriptions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all subscriptions for the current user"""
    
    result = db.execute(text("""
        SELECT 
            us.id,
            us.plan_id,
            sp.name as plan_name,
            sp.description as plan_description,
            c.name as category_name,
            us.status,
            us.started_at,
            us.expires_at,
            us.test_attempts_used,
            us.chatbot_queries_used,
            us.auto_renew
        FROM user_subscriptions us
        JOIN subscription_plans sp ON us.plan_id = sp.id
        LEFT JOIN categories c ON sp.category_id = c.id
        WHERE us.user_id = :user_id
        ORDER BY us.created_at DESC
    """), {"user_id": current_user.id})
    
    subscriptions = []
    current_time = datetime.utcnow()
    
    for row in result.fetchall():
        expires_at = datetime.fromisoformat(row[7]) if row[7] else current_time
        days_remaining = max(0, (expires_at - current_time).days)
        is_expired = expires_at < current_time
        
        subscriptions.append(UserSubscriptionResponse(
            id=row[0],
            plan_id=row[1],
            plan_name=row[2],
            plan_description=row[3] or "Premium access to learning content",
            category_name=row[4] or "General",
            status=row[5],
            started_at=row[6],
            expires_at=row[7],
            days_remaining=days_remaining,
            is_expired=is_expired,
            test_attempts_used=row[8] or 0,
            chatbot_queries_used=row[9] or 0,
            auto_renew=bool(row[10])
        ))
    
    return subscriptions

@router.get("/subscription-usage", response_model=List[SubscriptionUsageResponse])
async def get_subscription_usage(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get usage statistics for user's active subscriptions"""
    
    result = db.execute(text("""
        SELECT 
            us.id as subscription_id,
            sp.name as plan_name,
            sp.max_mcqs_per_day,
            sp.max_tests_per_month,
            sp.analytics_enabled,
            sp.priority_support
        FROM user_subscriptions us
        JOIN subscription_plans sp ON us.plan_id = sp.id
        WHERE us.user_id = :user_id 
        AND us.status = 'active'
        AND us.expires_at > :current_time
    """), {"user_id": current_user.id, "current_time": datetime.utcnow()})
    
    usage_stats = []
    
    for row in result.fetchall():
        # TODO: Calculate actual usage from test attempts and MCQ usage tables
        # For now, using placeholder values
        mcqs_used_today = 0  # Would query daily MCQ usage
        tests_taken_this_month = 0  # Would query monthly test attempts
        
        usage_stats.append(SubscriptionUsageResponse(
            subscription_id=row[0],
            plan_name=row[1],
            max_mcqs_per_day=row[2] or 50,
            max_tests_per_month=row[3] or 10,
            mcqs_used_today=mcqs_used_today,
            tests_taken_this_month=tests_taken_this_month,
            analytics_enabled=bool(row[4]),
            priority_support=bool(row[5])
        ))
    
    return usage_stats

@router.get("/enrolled-categories", response_model=List[CategoryAccessResponse])
async def get_enrolled_categories(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all categories the user has active subscriptions for"""
    
    result = db.execute(text("""
        SELECT DISTINCT
            c.id as category_id,
            c.name as category_name,
            c.description as category_description,
            us.status,
            us.expires_at,
            COUNT(DISTINCT s.id) as subjects_count
        FROM user_subscriptions us
        JOIN subscription_plans sp ON us.plan_id = sp.id
        JOIN categories c ON sp.category_id = c.id
        LEFT JOIN subjects s ON s.category_id = c.id
        WHERE us.user_id = :user_id
        AND us.status = 'active'
        AND us.expires_at > :current_time
        GROUP BY c.id, c.name, c.description, us.status, us.expires_at
        ORDER BY c.name
    """), {"user_id": current_user.id, "current_time": datetime.utcnow()})
    
    categories = []
    current_time = datetime.utcnow()
    
    for row in result.fetchall():
        expires_at = datetime.fromisoformat(row[4]) if row[4] else current_time
        days_remaining = max(0, (expires_at - current_time).days)
        
        # TODO: Get actual test series and live test counts
        test_series_count = 0  # Would query test_series table
        upcoming_live_tests = 0  # Would query live tests table
        
        categories.append(CategoryAccessResponse(
            category_id=row[0],
            category_name=row[1],
            category_description=row[2] or "Access to premium learning content",
            subscription_status=row[3],
            expires_at=row[4],
            days_remaining=days_remaining,
            subjects_count=row[5],
            test_series_count=test_series_count,
            upcoming_live_tests=upcoming_live_tests
        ))
    
    return categories

@router.post("/subscriptions/{subscription_id}/cancel")
async def cancel_subscription(
    subscription_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Cancel a user's subscription"""
    
    # Check if subscription belongs to user
    result = db.execute(text("""
        SELECT id, status, expires_at FROM user_subscriptions
        WHERE id = :subscription_id AND user_id = :user_id
    """), {"subscription_id": subscription_id, "user_id": current_user.id})
    
    subscription = result.fetchone()
    
    if not subscription:
        raise HTTPException(status_code=404, detail="Subscription not found")
    
    if subscription[1] != 'active':
        raise HTTPException(status_code=400, detail="Subscription is not active")
    
    # Update subscription status to cancelled
    db.execute(text("""
        UPDATE user_subscriptions 
        SET status = 'cancelled', auto_renew = 0, updated_at = :updated_at
        WHERE id = :subscription_id
    """), {"subscription_id": subscription_id, "updated_at": datetime.utcnow()})
    
    db.commit()
    
    return {
        "success": True,
        "message": "Subscription cancelled successfully",
        "subscription_id": subscription_id
    }

@router.post("/subscriptions/{subscription_id}/renew")
async def renew_subscription(
    subscription_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Renew a user's subscription (placeholder for future payment integration)"""
    
    # Check if subscription belongs to user
    result = db.execute(text("""
        SELECT us.id, us.status, sp.name, sp.price 
        FROM user_subscriptions us
        JOIN subscription_plans sp ON us.plan_id = sp.id
        WHERE us.id = :subscription_id AND us.user_id = :user_id
    """), {"subscription_id": subscription_id, "user_id": current_user.id})
    
    subscription = result.fetchone()
    
    if not subscription:
        raise HTTPException(status_code=404, detail="Subscription not found")
    
    return {
        "success": False,
        "message": "Renewal requires payment processing",
        "subscription_id": subscription_id,
        "plan_name": subscription[2],
        "renewal_price": float(subscription[3]),
        "redirect_to": "/subscriptions/purchase"
    }