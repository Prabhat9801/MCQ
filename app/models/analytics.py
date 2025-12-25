"""
Enhanced Test Activity and Analytics models for comprehensive tracking
"""

from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON, Boolean, Enum as SQLEnum, Float, Text
from sqlalchemy.orm import relationship
from datetime import datetime
import enum

from app.core.database import Base


class ActivityType(str, enum.Enum):
    """Types of user activities during test"""
    QUESTION_VIEWED = "question_viewed"
    ANSWER_SELECTED = "answer_selected"  
    ANSWER_CHANGED = "answer_changed"
    ANSWER_CLEARED = "answer_cleared"
    QUESTION_FLAGGED = "question_flagged"
    QUESTION_UNFLAGGED = "question_unflagged"
    TEST_PAUSED = "test_paused"
    TEST_RESUMED = "test_resumed"
    NAVIGATION = "navigation"  # Forward/backward navigation


class TestActivity(Base):
    """Track every user interaction during test"""
    __tablename__ = "test_activities"
    
    id = Column(Integer, primary_key=True, index=True)
    attempt_id = Column(Integer, ForeignKey("test_attempts.id", ondelete="CASCADE"), nullable=False)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=True)
    
    # Activity details
    activity_type = Column(SQLEnum(ActivityType), nullable=False)
    activity_data = Column(JSON, nullable=True)  # Store activity-specific data
    timestamp = Column(DateTime, default=datetime.utcnow)
    
    # Time tracking
    time_from_start = Column(Integer, nullable=False)  # Seconds from test start
    time_on_question = Column(Integer, nullable=True)  # Time spent on current question
    
    # Context
    current_question_number = Column(Integer, nullable=True)
    total_questions = Column(Integer, nullable=True)
    
    # Relationships
    attempt = relationship("TestAttempt", back_populates="activities")
    question = relationship("Question")


class QuestionAnalytics(Base):
    """Detailed analytics for each question in an attempt"""
    __tablename__ = "question_analytics"
    
    id = Column(Integer, primary_key=True, index=True)
    attempt_id = Column(Integer, ForeignKey("test_attempts.id", ondelete="CASCADE"), nullable=False)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    
    # Time tracking
    first_viewed_at = Column(DateTime, nullable=True)
    last_activity_at = Column(DateTime, nullable=True)
    total_time_spent = Column(Integer, default=0)  # Total seconds spent on this question
    
    # Answer tracking
    initial_answer = Column(String(10), nullable=True)  # First selected answer
    final_answer = Column(String(10), nullable=True)    # Final submitted answer
    answer_changes_count = Column(Integer, default=0)   # Number of times answer was changed
    answer_history = Column(JSON, nullable=True)        # [{answer: "A", timestamp: "..."}, ...]
    
    # Question behavior
    view_count = Column(Integer, default=0)             # Times question was viewed/visited
    was_flagged = Column(Boolean, default=False)        # Was question flagged for review
    was_skipped_initially = Column(Boolean, default=False)  # Skipped on first visit
    
    # Result analytics
    is_correct = Column(Boolean, nullable=True)
    marks_obtained = Column(Float, default=0.0)
    difficulty_perceived = Column(String(20), nullable=True)  # Easy/Medium/Hard (future feature)
    
    # Confidence and patterns
    confidence_score = Column(Float, nullable=True)     # User's confidence (future feature)
    hesitation_score = Column(Float, nullable=True)     # Calculated based on time and changes
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    attempt = relationship("TestAttempt")
    question = relationship("Question")


class TestAnalytics(Base):
    """Overall test analytics for an attempt"""
    __tablename__ = "test_analytics"
    
    id = Column(Integer, primary_key=True, index=True)
    attempt_id = Column(Integer, ForeignKey("test_attempts.id", ondelete="CASCADE"), nullable=False, unique=True)
    
    # Time patterns
    average_time_per_question = Column(Float, default=0.0)
    fastest_question_time = Column(Float, default=0.0)
    slowest_question_time = Column(Float, default=0.0)
    time_distribution = Column(JSON, nullable=True)  # Time spent in different phases
    
    # Answer patterns
    total_answer_changes = Column(Integer, default=0)
    questions_flagged = Column(Integer, default=0)
    questions_skipped_initially = Column(Integer, default=0)
    navigation_pattern = Column(JSON, nullable=True)  # Forward/backward navigation analysis
    
    # Performance analytics
    correct_in_first_attempt = Column(Integer, default=0)  # Questions correct without changes
    correct_after_changes = Column(Integer, default=0)     # Questions correct after modifications
    wrong_after_changes = Column(Integer, default=0)       # Questions wrong after modifications
    
    # Category-wise performance
    category_performance = Column(JSON, nullable=True)     # Performance by topic/category
    difficulty_performance = Column(JSON, nullable=True)   # Performance by difficulty level
    
    # Behavioral insights
    consistency_score = Column(Float, default=0.0)         # How consistent was the performance
    time_management_score = Column(Float, default=0.0)     # How well time was managed
    decision_confidence = Column(Float, default=0.0)       # Based on answer changes
    
    # Comparison metrics
    percentile_rank = Column(Float, nullable=True)
    rank_among_peers = Column(Integer, nullable=True)
    
    # Metadata
    calculated_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    attempt = relationship("TestAttempt", back_populates="analytics", uselist=False)