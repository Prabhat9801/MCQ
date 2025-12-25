"""
Payment Gateway Simulation Module
Simulates Stripe, Razorpay, and other payment methods
"""

from enum import Enum
from datetime import datetime
import random
import string

class PaymentStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class PaymentMethod(str, Enum):
    STRIPE = "stripe"
    RAZORPAY = "razorpay"
    MANUAL = "manual"

class PaymentSimulator:
    """Simulates payment gateway responses"""
    
    @staticmethod
    def generate_transaction_id(method: str) -> str:
        """Generate realistic transaction ID"""
        prefix_map = {
            "stripe": "pi_",
            "razorpay": "pay_",
            "manual": "man_"
        }
        
        prefix = prefix_map.get(method, "txn_")
        random_part = ''.join(random.choices(string.ascii_lowercase + string.digits, k=24))
        return f"{prefix}{random_part}"
    
    @staticmethod
    def simulate_payment(amount: float, method: str, user_id: int) -> dict:
        """Simulate payment processing"""
        
        # Simulate processing time
        import time
        time.sleep(0.5)  # Simulate network delay
        
        # Generate transaction ID
        transaction_id = PaymentSimulator.generate_transaction_id(method)
        
        # Simulate different success rates by payment method
        success_rates = {
            "stripe": 0.95,  # 95% success rate
            "razorpay": 0.92,  # 92% success rate
            "manual": 1.0    # Always succeeds (admin approval)
        }
        
        success_rate = success_rates.get(method, 0.90)
        is_successful = random.random() < success_rate
        
        if is_successful:
            return {
                "status": PaymentStatus.COMPLETED,
                "transaction_id": transaction_id,
                "amount": amount,
                "currency": "INR",
                "payment_method": method,
                "gateway_response": {
                    "message": "Payment processed successfully",
                    "gateway_transaction_id": transaction_id,
                    "processed_at": datetime.utcnow().isoformat(),
                    "gateway_fee": round(amount * 0.029, 2) if method == "stripe" else round(amount * 0.022, 2)
                },
                "success": True
            }
        else:
            # Simulate different failure reasons
            failure_reasons = [
                "Insufficient funds",
                "Card declined by bank",
                "Invalid card details",
                "Transaction timeout",
                "Bank server error"
            ]
            
            return {
                "status": PaymentStatus.FAILED,
                "transaction_id": transaction_id,
                "amount": amount,
                "currency": "INR", 
                "payment_method": method,
                "gateway_response": {
                    "message": random.choice(failure_reasons),
                    "error_code": f"E{random.randint(1000, 9999)}",
                    "processed_at": datetime.utcnow().isoformat()
                },
                "success": False
            }

class PaymentValidator:
    """Validates payment data and business rules"""
    
    @staticmethod
    def validate_amount(amount: float) -> tuple[bool, str]:
        """Validate payment amount"""
        if amount <= 0:
            return False, "Amount must be greater than 0"
        
        if amount > 50000:  # Max transaction limit
            return False, "Amount exceeds maximum limit of ₹50,000"
        
        if amount < 100:  # Minimum transaction
            return False, "Minimum transaction amount is ₹100"
        
        return True, "Amount is valid"
    
    @staticmethod
    def validate_payment_method(method: str) -> tuple[bool, str]:
        """Validate payment method"""
        valid_methods = ["stripe", "razorpay", "manual"]
        
        if method not in valid_methods:
            return False, f"Invalid payment method. Supported: {', '.join(valid_methods)}"
        
        return True, "Payment method is valid"
    
    @staticmethod
    def validate_user_eligibility(user_id: int, plan_price: float) -> tuple[bool, str]:
        """Validate if user is eligible for purchase"""
        # Add business logic here
        # For now, just basic checks
        
        if user_id <= 0:
            return False, "Invalid user ID"
        
        # Could add checks for:
        # - User account status
        # - Previous failed payments
        # - Credit limits
        # - Geographic restrictions
        
        return True, "User is eligible for purchase"

# Example usage and testing
if __name__ == "__main__":
    print("🧪 Payment Gateway Simulation Test")
    print("=" * 40)
    
    # Test payment simulation
    simulator = PaymentSimulator()
    
    for method in ["stripe", "razorpay", "manual"]:
        print(f"\n💳 Testing {method.upper()} payment...")
        
        result = simulator.simulate_payment(999.0, method, 1)
        
        if result["success"]:
            print(f"✅ Payment successful!")
            print(f"   Transaction ID: {result['transaction_id']}")
            print(f"   Amount: ₹{result['amount']}")
            print(f"   Gateway Fee: ₹{result['gateway_response']['gateway_fee']}")
        else:
            print(f"❌ Payment failed!")
            print(f"   Reason: {result['gateway_response']['message']}")
            print(f"   Error Code: {result['gateway_response']['error_code']}")
    
    print(f"\n" + "=" * 40)