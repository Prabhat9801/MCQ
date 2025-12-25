"""Test-taking and attempt endpoints"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional, Dict
from datetime import datetime
import logging

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.test import Test, Question, TestStatus, TestSeries
from app.models.attempt import TestAttempt, AttemptStatus
from app.models.analytics import ActivityType
from app.services.analytics_service import TestResultCalculator, ActivityTracker

logger = logging.getLogger(__name__)

router = APIRouter()

def _convert_letter_to_index(letter: str) -> int:
    """Convert letter to numeric index (A->0, B->1, etc.)"""
    if not letter:
        return -1
    try:
        # Handle both uppercase and lowercase
        letter_upper = letter.upper()
        if letter_upper in ['A', 'B', 'C', 'D', 'E', 'F']:
            return ord(letter_upper) - ord('A')
        # If already numeric, return as is
        return int(letter)
    except (ValueError, TypeError):
        return -1

class StartTestResponse(BaseModel):
    attempt_id: int
    test: dict
    questions: List[dict]

class SaveAnswerRequest(BaseModel):
    question_id: int
    selected_option: str
    time_spent: Optional[int] = None
    previous_answer: Optional[str] = None

class TrackActivityRequest(BaseModel):
    question_id: Optional[int] = None
    activity_type: str  # ActivityType enum value
    activity_data: Optional[Dict] = None
    time_from_start: int
    time_on_question: Optional[int] = None

class SaveProgressRequest(BaseModel):
    answers: Dict[str, str]
    time_remaining: int
    activities: Optional[List[TrackActivityRequest]] = []

class SubmitTestRequest(BaseModel):
    answers: Dict[str, str]
    activities: Optional[List[TrackActivityRequest]] = []
    final_time_spent: Optional[int] = None


@router.get("/")
async def get_available_tests(
    subject_id: Optional[int] = None,
    is_free: Optional[bool] = None, 
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    """Get all available (active) tests with optional filtering"""
    try:
        logger.info(f"Getting tests: subject_id={subject_id}, is_free={is_free}, skip={skip}, limit={limit}")
        
        # Base query for active/published tests (visible to students)
        query = db.query(Test).filter(
            Test.status.in_([TestStatus.ACTIVE, TestStatus.PUBLISHED])
        )
        
        # Apply subject filter through TestSeries join
        if subject_id is not None:
            query = query.join(TestSeries).filter(TestSeries.subject_id == subject_id)
            
        # Apply is_free filter
        if is_free is not None:
            query = query.filter(Test.is_free == is_free)
            
        # Get total count before pagination
        total = query.count()
        
        # Apply pagination
        tests = query.offset(skip).limit(limit).all()
        
        logger.info(f"Found {total} total tests, returning {len(tests)} tests")
        
        # Build response - ALWAYS return a valid structure
        result = {
            "total": total,
            "tests": []
        }
        
        for test in tests:
            try:
                # Get test series info safely
                test_series = test.test_series
                if not test_series:
                    logger.warning(f"Test {test.id} has no test_series")
                    continue
                    
                # Count questions safely  
                question_count = db.query(Question).filter(Question.test_id == test.id).count()
                
                test_data = {
                    "id": test.id,
                    "title": test.name,
                    "description": test.description or "",
                    "test_series_id": test.test_series_id,
                    "test_series_name": test_series.name if test_series else "Unknown",
                    "subject_id": test_series.subject_id if test_series else None,
                    "question_count": question_count,
                    "duration_minutes": test.duration_minutes,
                    "total_marks": test.total_marks,
                    "is_free": test.is_free,
                    "test_type": test.test_type.value if test.test_type else "unknown",
                    "status": test.status.value if test.status else "unknown",
                    "created_at": test.created_at.isoformat() if test.created_at else None,
                    "updated_at": test.updated_at.isoformat() if test.updated_at else None
                }
                
                result["tests"].append(test_data)
                
            except Exception as e:
                logger.error(f"Error processing test {test.id}: {e}")
                continue
        
        logger.info(f"Returning response with {len(result['tests'])} tests")
        return result
        
    except Exception as e:
        logger.error(f"Error getting available tests: {e}")
        raise HTTPException(status_code=500, detail=f"Error retrieving tests: {str(e)}")


@router.get("/{test_id}")
async def get_test_details(
    test_id: int,
    db: Session = Depends(get_db)
):
    """Get test details (without questions/answers)"""
    test = db.query(Test).filter(Test.id == test_id, Test.status == TestStatus.ACTIVE).first()
    if not test:
        raise HTTPException(status_code=404, detail="Test not found or not active")
    
    question_count = db.query(Question).filter(Question.test_id == test.id).count()
    
    return {
        "id": test.id,
        "title": test.name,
        "slug": test.slug,
        "description": getattr(test, 'description', ''),
        "duration": test.duration_minutes,
        "total_marks": test.total_marks,
        "question_count": question_count,
        "is_free": test.is_free,
        "test_type": test.test_type.value if hasattr(test.test_type, 'value') else test.test_type
    }


@router.get("/{test_id}/questions")
async def get_test_questions(
    test_id: int,
    db: Session = Depends(get_db)
):
    """Get all questions for a test (for admin/preview)"""
    test = db.query(Test).filter(Test.id == test_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="Test not found")
    
    questions = db.query(Question).filter(Question.test_id == test.id).order_by(Question.question_number).all()
    
    return [
        {
            "id": q.id,
            "question_text": q.question_text,
            "options": q.options,
            "correct_answer_indices": q.correct_answer_indices,
            "explanation": q.explanation,
            "marks": q.marks,
            "difficulty_level": q.difficulty_level,
            "question_number": q.question_number
        }
        for q in questions
    ]


@router.post("/{test_id}/start", response_model=StartTestResponse)
async def start_test(test_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Start a test attempt"""
    test = db.query(Test).filter(Test.id == test_id, Test.status == TestStatus.ACTIVE).first()
    if not test:
        raise HTTPException(status_code=404, detail="Test not found or not active")
    
    # Get questions
    questions = db.query(Question).filter(Question.test_id == test_id).order_by(Question.question_number).all()
    
    # Create attempt
    attempt = TestAttempt(
        user_id=current_user.id,
        test_id=test_id,
        total_questions=len(questions),
        status=AttemptStatus.IN_PROGRESS
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    
    # Return questions without correct answers
    questions_data = []
    for q in questions:
        questions_data.append({
            "id": q.id,
            "question_number": q.question_number,
            "question_text": q.question_text,
            "options": q.options,
            "marks": q.marks,
            "question_type": q.question_type
        })
    
    return {
        "attempt_id": attempt.id,
        "test": {
            "id": test.id,
            "name": test.name,
            "duration_minutes": test.duration_minutes,
            "total_marks": test.total_marks
        },
        "questions": questions_data
    }


@router.patch("/attempts/{attempt_id}/answer")
async def save_answer(
    attempt_id: int,
    request: SaveAnswerRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Save individual answer for auto-save functionality with activity tracking"""
    attempt = db.query(TestAttempt).filter(
        TestAttempt.id == attempt_id,
        TestAttempt.user_id == current_user.id
    ).first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    if attempt.status == AttemptStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Test already completed")
    
    # Initialize activity tracker
    activity_tracker = ActivityTracker(db)
    
    # Get previous answer to detect changes
    if attempt.answers is None:
        attempt.answers = {}
    
    previous_answer = attempt.answers.get(str(request.question_id))
    
    # Update the answers dictionary
    attempt.answers[str(request.question_id)] = request.selected_option
    attempt.updated_at = datetime.utcnow()
    
    # Track activity
    activity_type = ActivityType.ANSWER_SELECTED if not previous_answer else ActivityType.ANSWER_CHANGED
    activity_data = {
        "selected_option": request.selected_option,
        "previous_option": previous_answer,
        "question_id": request.question_id
    }
    
    # Calculate time from start
    time_from_start = 0
    if attempt.started_at:
        time_from_start = int((datetime.utcnow() - attempt.started_at).total_seconds())
    
    try:
        activity_tracker.track_activity(
            attempt_id=attempt_id,
            activity_type=activity_type,
            question_id=request.question_id,
            activity_data=activity_data,
            time_from_start=time_from_start,
            time_on_question=request.time_spent
        )
    except Exception as e:
        logger.warning(f"Failed to track activity: {e}")
    
    db.commit()
    
    return {"message": "Answer saved successfully"}


@router.post("/attempts/{attempt_id}/track-activity")
async def track_activity(
    attempt_id: int,
    request: TrackActivityRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Track user activity during test"""
    attempt = db.query(TestAttempt).filter(
        TestAttempt.id == attempt_id,
        TestAttempt.user_id == current_user.id
    ).first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    if attempt.status == AttemptStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Test already completed")
    
    try:
        activity_tracker = ActivityTracker(db)
        activity_type = ActivityType(request.activity_type)
        
        activity_tracker.track_activity(
            attempt_id=attempt_id,
            activity_type=activity_type,
            question_id=request.question_id,
            activity_data=request.activity_data,
            time_from_start=request.time_from_start,
            time_on_question=request.time_on_question
        )
        
        return {"message": "Activity tracked successfully"}
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid activity type: {request.activity_type}")
    except Exception as e:
        logger.error(f"Error tracking activity: {e}")
        raise HTTPException(status_code=500, detail="Failed to track activity")


@router.post("/attempts/{attempt_id}/save")
async def save_progress(
    attempt_id: int,
    request: SaveProgressRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Save test progress for resuming later"""
    attempt = db.query(TestAttempt).filter(
        TestAttempt.id == attempt_id,
        TestAttempt.user_id == current_user.id
    ).first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    if attempt.status == AttemptStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Test already completed")
    
    # Update progress
    attempt.answers = request.answers
    attempt.time_remaining = request.time_remaining
    attempt.updated_at = datetime.utcnow()
    
    db.commit()
    
    return {"message": "Progress saved successfully"}


@router.post("/attempts/{attempt_id}/submit")
async def submit_test(
    attempt_id: int,
    request: SubmitTestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Submit test answers with comprehensive tracking"""
    attempt = db.query(TestAttempt).filter(
        TestAttempt.id == attempt_id,
        TestAttempt.user_id == current_user.id
    ).first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    if attempt.status == AttemptStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Test already submitted")
    
    try:
        # Track any final activities
        activity_tracker = ActivityTracker(db)
        for activity_req in request.activities or []:
            try:
                activity_type = ActivityType(activity_req.activity_type)
                activity_tracker.track_activity(
                    attempt_id=attempt_id,
                    activity_type=activity_type,
                    question_id=activity_req.question_id,
                    activity_data=activity_req.activity_data,
                    time_from_start=activity_req.time_from_start,
                    time_on_question=activity_req.time_on_question
                )
            except Exception as e:
                logger.warning(f"Failed to track final activity: {e}")
        
        # Update attempt with final answers
        attempt.status = AttemptStatus.COMPLETED
        attempt.completed_at = datetime.utcnow()
        attempt.answers = request.answers
        
        # Calculate time taken
        if attempt.started_at:
            attempt.time_taken_seconds = int((attempt.completed_at - attempt.started_at).total_seconds())
        
        db.commit()
        
        # Calculate comprehensive results using our analytics service
        result_calculator = TestResultCalculator(db)
        comprehensive_results = result_calculator.calculate_complete_results(attempt_id)
        
        # Update attempt with calculated scores
        attempt.score = comprehensive_results.get("score", 0)
        attempt.total_marks = comprehensive_results.get("total_marks", 0)
        attempt.percentage = comprehensive_results.get("percentage", 0)
        attempt.correct_answers = comprehensive_results.get("correct_answers", 0)
        attempt.wrong_answers = comprehensive_results.get("wrong_answers", 0)
        attempt.attempted_questions = comprehensive_results.get("attempted_questions", 0)
        attempt.unanswered = comprehensive_results.get("unanswered", 0)
        
        db.commit()
        
        return {
            "message": "Test submitted successfully",
            "attempt_id": attempt_id,
            "score": comprehensive_results.get("score", 0),
            "total_marks": comprehensive_results.get("total_marks", 0),
            "percentage": comprehensive_results.get("percentage", 0),
            "correct_answers": comprehensive_results.get("correct_answers", 0),
            "total_questions": comprehensive_results.get("total_questions", 0),
            "time_taken": comprehensive_results.get("time_taken", 0)
        }
        
    except Exception as e:
        logger.error(f"Error submitting test: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to submit test")


@router.get("/attempts")
async def list_user_attempts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all user's test attempts (for debugging)"""
    attempts = db.query(TestAttempt).filter(
        TestAttempt.user_id == current_user.id
    ).order_by(TestAttempt.created_at.desc()).limit(10).all()
    
    return {
        "attempts": [
            {
                "id": attempt.id,
                "test_id": attempt.test_id,
                "status": attempt.status.value if attempt.status else "unknown",
                "score": attempt.score,
                "created_at": attempt.created_at.isoformat() if attempt.created_at else None,
                "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None
            }
            for attempt in attempts
        ]
    }


@router.get("/attempts/{attempt_id}/results")
async def get_attempt_results(
    attempt_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get comprehensive detailed results of a test attempt"""
    attempt = db.query(TestAttempt).filter(
        TestAttempt.id == attempt_id,
        TestAttempt.user_id == current_user.id
    ).first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    if attempt.status != AttemptStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Test not yet completed")
    
    try:
        # Use our comprehensive analytics service
        result_calculator = TestResultCalculator(db)
        comprehensive_results = result_calculator.calculate_complete_results(attempt_id)
        
        return comprehensive_results
        
    except Exception as e:
        logger.error(f"Error calculating comprehensive results: {e}")
        
        # Fallback to basic results if analytics fails
        test = db.query(Test).filter(Test.id == attempt.test_id).first()
        questions = db.query(Question).filter(Question.test_id == test.id).order_by(Question.question_number).all()
        
        # Build basic results
        question_results = []
        for question in questions:
            user_answer = attempt.answers.get(str(question.id)) if attempt.answers else None
            is_correct = False
            
            if user_answer and question.correct_answer_indices:
                # Convert user answer from letter to index if needed (A->0, B->1, C->2, D->3)
                user_answer_index = _convert_letter_to_index(user_answer)
                if isinstance(question.correct_answer_indices, list):
                    is_correct = user_answer_index in question.correct_answer_indices
                elif isinstance(question.correct_answer_indices, int):
                    is_correct = user_answer_index == question.correct_answer_indices
                else:
                    is_correct = user_answer_index == int(question.correct_answer_indices)
            
            # Convert answers to letters for display
            user_answer_letter = chr(65 + int(user_answer)) if user_answer and user_answer.isdigit() else user_answer
            correct_answer_indices = question.correct_answer_indices
            if isinstance(correct_answer_indices, list) and correct_answer_indices:
                correct_answer_letter = chr(65 + correct_answer_indices[0])
            elif isinstance(correct_answer_indices, int):
                correct_answer_letter = chr(65 + correct_answer_indices)
            else:
                correct_answer_letter = str(correct_answer_indices)
            
            question_results.append({
                "question_id": question.id,
                "question_number": question.question_number,
                "question_text": question.question_text,
                "options": question.options or [],
                "user_answer": user_answer,
                "user_answer_letter": user_answer_letter,
                "correct_answer": question.correct_answer_indices,
                "correct_answer_letter": correct_answer_letter,
                "is_correct": is_correct,
                "marks": question.marks,
                "marks_obtained": question.marks if is_correct else 0,
                "explanation": question.explanation or "",
                "difficulty_level": question.difficulty_level.value if question.difficulty_level else "medium",
                "topic_tags": question.topic_tags or []
            })
        
        # Calculate time taken
        time_taken_seconds = 0
        if attempt.started_at and attempt.completed_at:
            time_taken_seconds = int((attempt.completed_at - attempt.started_at).total_seconds())
        
        return {
            "attempt_id": attempt.id,
            "test_id": test.id,
            "test_name": test.name,
            "user_id": attempt.user_id,
            "status": attempt.status.value,
            "score": attempt.score or 0,
            "total_marks": test.total_marks,
            "percentage": (attempt.score / test.total_marks * 100) if test.total_marks > 0 and attempt.score else 0,
            "total_questions": len(questions),
            "correct_answers": sum(1 for q in question_results if q["is_correct"]),
            "wrong_answers": sum(1 for q in question_results if not q["is_correct"] and q["user_answer"]),
            "unanswered": sum(1 for q in question_results if not q["user_answer"]),
            "time_taken": time_taken_seconds,
            "duration_minutes": test.duration_minutes,
            "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
            "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None,
            "question_results": question_results,
            "calculated_at": datetime.utcnow().isoformat()
        }


@router.get("/history")
async def get_user_test_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    skip: int = 0,
    limit: int = 20
):
    """Get user's complete test history with basic analytics"""
    try:
        # Get user's completed attempts
        attempts = db.query(TestAttempt).filter(
            TestAttempt.user_id == current_user.id,
            TestAttempt.status == AttemptStatus.COMPLETED
        ).order_by(TestAttempt.completed_at.desc()).offset(skip).limit(limit).all()
        
        history = []
        for attempt in attempts:
            test = db.query(Test).filter(Test.id == attempt.test_id).first()
            
            # Calculate time taken
            time_taken = 0
            if attempt.started_at and attempt.completed_at:
                time_taken = int((attempt.completed_at - attempt.started_at).total_seconds())
            
            history.append({
                "attempt_id": attempt.id,
                "test_id": test.id,
                "test_name": test.name,
                "score": attempt.score or 0,
                "total_marks": test.total_marks,
                "percentage": attempt.percentage or 0,
                "correct_answers": attempt.correct_answers or 0,
                "total_questions": attempt.total_questions or 0,
                "time_taken": time_taken,
                "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
                "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None
            })
        
        # Get total count for pagination
        total = db.query(TestAttempt).filter(
            TestAttempt.user_id == current_user.id,
            TestAttempt.status == AttemptStatus.COMPLETED
        ).count()
        
        return {
            "history": history,
            "total": total,
            "skip": skip,
            "limit": limit
        }
        
    except Exception as e:
        logger.error(f"Error getting test history: {e}")
        raise HTTPException(status_code=500, detail="Failed to get test history")


@router.get("/analytics/summary")
async def get_user_analytics_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user's overall performance analytics summary"""
    try:
        # Get user's completed attempts
        attempts = db.query(TestAttempt).filter(
            TestAttempt.user_id == current_user.id,
            TestAttempt.status == AttemptStatus.COMPLETED
        ).all()
        
        if not attempts:
            return {
                "total_tests": 0,
                "average_score": 0,
                "best_score": 0,
                "total_time_spent": 0,
                "performance_trend": []
            }
        
        # Calculate summary statistics
        total_tests = len(attempts)
        scores = [attempt.percentage or 0 for attempt in attempts]
        average_score = sum(scores) / len(scores) if scores else 0
        best_score = max(scores) if scores else 0
        
        # Calculate total time spent
        total_time = 0
        for attempt in attempts:
            if attempt.started_at and attempt.completed_at:
                total_time += int((attempt.completed_at - attempt.started_at).total_seconds())
        
        # Get performance trend (last 10 tests)
        recent_attempts = sorted(attempts, key=lambda x: x.completed_at or datetime.min)[-10:]
        performance_trend = [
            {
                "test_name": db.query(Test).filter(Test.id == attempt.test_id).first().name,
                "percentage": attempt.percentage or 0,
                "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None
            }
            for attempt in recent_attempts
        ]
        
        return {
            "total_tests": total_tests,
            "average_score": round(average_score, 2),
            "best_score": round(best_score, 2),
            "total_time_spent": total_time,
            "performance_trend": performance_trend
        }
        
    except Exception as e:
        logger.error(f"Error getting analytics summary: {e}")
        raise HTTPException(status_code=500, detail="Failed to get analytics summary")
