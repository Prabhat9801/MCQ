"""
Email notification service
Sends emails for various events
"""
from typing import Optional
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.core.config import settings
from app.core.logging_config import logger


class EmailService:
    """Email notification service"""
    
    def __init__(self):
        self.smtp_server = settings.SMTP_SERVER if hasattr(settings, 'SMTP_SERVER') else "smtp.gmail.com"
        self.smtp_port = settings.SMTP_PORT if hasattr(settings, 'SMTP_PORT') else 587
        self.sender_email = settings.SENDER_EMAIL if hasattr(settings, 'SENDER_EMAIL') else "noreply@mcqplatform.com"
        self.sender_password = settings.SENDER_PASSWORD if hasattr(settings, 'SENDER_PASSWORD') else ""
        self.enabled = hasattr(settings, 'SENDER_PASSWORD') and settings.SENDER_PASSWORD
        
        if not self.enabled:
            logger.warning("Email service disabled - SENDER_PASSWORD not configured")
    
    def send_email(
        self,
        to_email: str,
        subject: str,
        body: str,
        html: bool = True
    ) -> bool:
        """Send an email"""
        if not self.enabled:
            logger.info(f"Email not sent (service disabled): {subject} to {to_email}")
            return False
        
        try:
            message = MIMEMultipart("alternative")
            message["Subject"] = subject
            message["From"] = self.sender_email
            message["To"] = to_email
            
            if html:
                part = MIMEText(body, "html")
            else:
                part = MIMEText(body, "plain")
            
            message.attach(part)
            
            with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                server.starttls()
                server.login(self.sender_email, self.sender_password)
                server.send_message(message)
            
            logger.info(f"Email sent successfully to {to_email}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            return False
    
    def send_welcome_email(self, user_email: str, user_name: str) -> bool:
        """Send welcome email to new user"""
        subject = "Welcome to Smart MCQ Platform!"
        body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                    <h1 style="color: #2563eb;">Welcome to Smart MCQ Platform!</h1>
                    <p>Hi {user_name},</p>
                    <p>Thank you for registering with us. We're excited to have you on board!</p>
                    <p>You can now:</p>
                    <ul>
                        <li>Browse test categories and subjects</li>
                        <li>Take AI-generated MCQ tests</li>
                        <li>View detailed results with explanations</li>
                        <li>Track your performance over time</li>
                    </ul>
                    <p>Get started by logging in and exploring our test library!</p>
                    <p>Best regards,<br>Smart MCQ Platform Team</p>
                </div>
            </body>
        </html>
        """
        return self.send_email(user_email, subject, body)
    
    def send_test_result_email(
        self,
        user_email: str,
        user_name: str,
        test_name: str,
        score: int,
        total_marks: int,
        percentage: float
    ) -> bool:
        """Send test result notification"""
        subject = f"Test Results: {test_name}"
        body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                    <h1 style="color: #2563eb;">Test Results</h1>
                    <p>Hi {user_name},</p>
                    <p>You have completed the test: <strong>{test_name}</strong></p>
                    <div style="background: #f3f4f6; padding: 20px; border-radius: 8px; margin: 20px 0;">
                        <h2 style="margin-top: 0;">Your Score</h2>
                        <p style="font-size: 24px; font-weight: bold; color: #2563eb; margin: 10px 0;">
                            {score}/{total_marks} ({percentage:.1f}%)
                        </p>
                    </div>
                    <p>Login to view detailed results and explanations for each question.</p>
                    <p>Keep practicing to improve your score!</p>
                    <p>Best regards,<br>Smart MCQ Platform Team</p>
                </div>
            </body>
        </html>
        """
        return self.send_email(user_email, subject, body)
    
    def send_password_reset_email(
        self,
        user_email: str,
        user_name: str,
        reset_token: str
    ) -> bool:
        """Send password reset email"""
        # In production, this would be a proper reset link
        reset_link = f"http://localhost:3000/reset-password?token={reset_token}"
        
        subject = "Password Reset Request"
        body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                    <h1 style="color: #2563eb;">Password Reset</h1>
                    <p>Hi {user_name},</p>
                    <p>We received a request to reset your password.</p>
                    <p>Click the link below to reset your password:</p>
                    <p style="margin: 20px 0;">
                        <a href="{reset_link}" 
                           style="background: #2563eb; color: white; padding: 12px 24px; 
                                  text-decoration: none; border-radius: 6px; display: inline-block;">
                            Reset Password
                        </a>
                    </p>
                    <p>If you didn't request this, you can safely ignore this email.</p>
                    <p>This link will expire in 1 hour.</p>
                    <p>Best regards,<br>Smart MCQ Platform Team</p>
                </div>
            </body>
        </html>
        """
        return self.send_email(user_email, subject, body)


# Global instance
email_service = EmailService()
