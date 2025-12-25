"""
Comprehensive Test Analytics and Result Calculation Service
"""

from sqlalchemy.orm import Session
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta
import json
import logging
from collections import defaultdict, Counter

from app.models.attempt import TestAttempt, AttemptStatus
from app.models.test import Test, Question, DifficultyLevel
from app.models.analytics import TestActivity, QuestionAnalytics, TestAnalytics, ActivityType

logger = logging.getLogger(__name__)


class TestResultCalculator:
    """Service for calculating comprehensive test results and analytics"""
    
    def __init__(self, db: Session):
        self.db = db
        
    def calculate_complete_results(self, attempt_id: int) -> Dict[str, Any]:
        """
        Calculate comprehensive results including:
        - Basic scoring
        - Time analysis
        - Question-wise analytics
        - Performance patterns
        - Behavioral insights
        """
        attempt = self.db.query(TestAttempt).filter(TestAttempt.id == attempt_id).first()
        if not attempt:
            raise ValueError("Attempt not found")
            
        test = self.db.query(Test).filter(Test.id == attempt.test_id).first()
        questions = self.db.query(Question).filter(Question.test_id == test.id).order_by(Question.question_number).all()
        activities = self.db.query(TestActivity).filter(TestActivity.attempt_id == attempt_id).order_by(TestActivity.timestamp).all()
        
        # Calculate basic scores
        basic_results = self._calculate_basic_scores(attempt, test, questions)
        
        # Calculate question-wise analytics
        question_analytics = self._calculate_question_analytics(attempt, questions, activities)
        
        # Calculate time analytics
        time_analytics = self._calculate_time_analytics(attempt, activities, questions)
        
        # Calculate behavioral analytics
        behavioral_analytics = self._calculate_behavioral_analytics(activities, question_analytics)
        
        # Calculate performance analytics
        performance_analytics = self._calculate_performance_analytics(questions, question_analytics)
        
        # Save analytics to database
        self._save_analytics_to_db(attempt_id, question_analytics, time_analytics, behavioral_analytics, performance_analytics)
        
        # Compile complete results
        complete_results = {
            **basic_results,
            "question_analytics": question_analytics,
            "time_analytics": time_analytics,
            "behavioral_analytics": behavioral_analytics,
            "performance_analytics": performance_analytics,
            "calculated_at": datetime.utcnow().isoformat()
        }
        
        return complete_results
    
    def _calculate_basic_scores(self, attempt: TestAttempt, test: Test, questions: List[Question]) -> Dict[str, Any]:
        """Calculate basic scoring metrics"""
        if not attempt.answers:
            attempt.answers = {}
            
        total_questions = len(questions)
        attempted_questions = 0
        correct_answers = 0
        total_marks = 0
        scored_marks = 0
        
        question_results = []
        
        for question in questions:
            user_answer = attempt.answers.get(str(question.id))
            is_attempted = user_answer is not None and user_answer != ""
            is_correct = False
            marks_obtained = 0
            
            if is_attempted:
                attempted_questions += 1
                
                # Convert user answer from letter to index if needed (A->0, B->1, C->2, D->3)
                user_answer_index = self._convert_letter_to_index(user_answer)
                
                # Handle different answer formats
                if isinstance(question.correct_answer_indices, list):
                    # For multiple choice questions
                    if user_answer_index in question.correct_answer_indices:
                        is_correct = True
                        marks_obtained = question.marks
                elif isinstance(question.correct_answer_indices, int):
                    # Single correct answer as integer
                    if user_answer_index == question.correct_answer_indices:
                        is_correct = True
                        marks_obtained = question.marks
                elif isinstance(question.correct_answer_indices, str):
                    # Single correct answer as string (legacy)
                    if user_answer_index == int(question.correct_answer_indices):
                        is_correct = True
                        marks_obtained = question.marks
                
                if is_correct:
                    correct_answers += 1
            
            total_marks += question.marks
            scored_marks += marks_obtained
            
            # Convert answer indices to letters for display
            user_answer_letter = self._convert_index_to_letter(user_answer) if user_answer else None
            correct_answer_letter = self._get_correct_answer_letter(question)
            
            question_results.append({
                "question_id": question.id,
                "question_number": question.question_number,
                "question_text": question.question_text,
                "options": question.options or [],
                "user_answer": user_answer,
                "user_answer_letter": user_answer_letter,
                "correct_answer": question.correct_answer_indices,
                "correct_answer_letter": correct_answer_letter,
                "is_attempted": is_attempted,
                "is_correct": is_correct,
                "marks": question.marks,
                "marks_obtained": marks_obtained,
                "explanation": question.explanation or "",
                "difficulty_level": question.difficulty_level.value if question.difficulty_level else "medium",
                "topic_tags": question.topic_tags or []
            })
        
        percentage = round((scored_marks / total_marks * 100), 2) if total_marks > 0 else 0
        accuracy = round((correct_answers / attempted_questions * 100), 2) if attempted_questions > 0 else 0
        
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
            "score": scored_marks,
            "total_marks": total_marks,
            "percentage": percentage,
            "accuracy": accuracy,
            "total_questions": total_questions,
            "attempted_questions": attempted_questions,
            "correct_answers": correct_answers,
            "wrong_answers": attempted_questions - correct_answers,
            "unanswered": total_questions - attempted_questions,
            "time_taken": time_taken_seconds,
            "duration_minutes": test.duration_minutes,
            "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
            "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None,
            "question_results": question_results
        }
    
    def _calculate_question_analytics(self, attempt: TestAttempt, questions: List[Question], activities: List[TestActivity]) -> Dict[str, Any]:
        """Calculate detailed analytics for each question"""
        question_analytics = {}
        
        # Group activities by question
        question_activities = defaultdict(list)
        for activity in activities:
            if activity.question_id:
                question_activities[activity.question_id].extend([activity])
        
        for question in questions:
            q_activities = question_activities.get(question.id, [])
            
            # Calculate time spent on question
            time_spent = 0
            view_count = 0
            answer_changes = []
            was_flagged = False
            first_viewed = None
            last_activity = None
            
            for activity in q_activities:
                if activity.activity_type == ActivityType.QUESTION_VIEWED:
                    view_count += 1
                    if not first_viewed:
                        first_viewed = activity.timestamp
                        
                elif activity.activity_type in [ActivityType.ANSWER_SELECTED, ActivityType.ANSWER_CHANGED]:
                    answer_data = activity.activity_data or {}
                    answer_changes.append({
                        "answer": answer_data.get("selected_option"),
                        "timestamp": activity.timestamp.isoformat(),
                        "time_from_start": activity.time_from_start
                    })
                    
                elif activity.activity_type == ActivityType.QUESTION_FLAGGED:
                    was_flagged = True
                    
                last_activity = activity.timestamp
                if activity.time_on_question:
                    time_spent += activity.time_on_question
            
            # Get final answer from attempt
            final_answer = attempt.answers.get(str(question.id)) if attempt.answers else None
            initial_answer = answer_changes[0]["answer"] if answer_changes else None
            
            # Calculate hesitation score based on time and changes
            hesitation_score = self._calculate_hesitation_score(time_spent, len(answer_changes), question.difficulty_level)
            
            question_analytics[str(question.id)] = {
                "question_id": question.id,
                "time_spent": time_spent,
                "view_count": view_count,
                "answer_changes_count": len(answer_changes),
                "answer_history": answer_changes,
                "initial_answer": initial_answer,
                "final_answer": final_answer,
                "was_flagged": was_flagged,
                "first_viewed_at": first_viewed.isoformat() if first_viewed else None,
                "last_activity_at": last_activity.isoformat() if last_activity else None,
                "hesitation_score": hesitation_score
            }
            
        return question_analytics
    
    def _calculate_time_analytics(self, attempt: TestAttempt, activities: List[TestActivity], questions: List[Question]) -> Dict[str, Any]:
        """Calculate time-based analytics"""
        if not activities:
            return {
                "total_time": 0,
                "average_time_per_question": 0,
                "time_distribution": {},
                "pacing_analysis": {}
            }
        
        # Calculate total time
        total_time = 0
        if attempt.started_at and attempt.completed_at:
            total_time = int((attempt.completed_at - attempt.started_at).total_seconds())
        
        # Calculate time per question
        question_times = defaultdict(int)
        for activity in activities:
            if activity.question_id and activity.time_on_question:
                question_times[activity.question_id] += activity.time_on_question
        
        times_list = list(question_times.values()) if question_times else [0]
        avg_time = sum(times_list) / len(times_list) if times_list else 0
        fastest_time = min(times_list) if times_list else 0
        slowest_time = max(times_list) if times_list else 0
        
        # Analyze pacing (time distribution across test duration)
        time_phases = self._analyze_pacing_phases(activities, total_time)
        
        return {
            "total_time": total_time,
            "average_time_per_question": round(avg_time, 2),
            "fastest_question_time": fastest_time,
            "slowest_question_time": slowest_time,
            "time_distribution": dict(question_times),
            "pacing_analysis": time_phases
        }
    
    def _calculate_behavioral_analytics(self, activities: List[TestActivity], question_analytics: Dict) -> Dict[str, Any]:
        """Calculate behavioral patterns and insights"""
        if not activities:
            return {}
        
        # Count different types of activities
        activity_counts = Counter([activity.activity_type.value for activity in activities])
        
        # Calculate navigation patterns
        navigation_activities = [a for a in activities if a.activity_type == ActivityType.NAVIGATION]
        forward_nav = sum(1 for a in navigation_activities if a.activity_data and a.activity_data.get("direction") == "forward")
        backward_nav = sum(1 for a in navigation_activities if a.activity_data and a.activity_data.get("direction") == "backward")
        
        # Calculate decision confidence based on answer changes
        total_changes = sum([qa.get("answer_changes_count", 0) for qa in question_analytics.values()])
        total_questions = len(question_analytics)
        decision_confidence = max(0, 100 - (total_changes / total_questions * 10)) if total_questions > 0 else 0
        
        # Calculate consistency score
        hesitation_scores = [qa.get("hesitation_score", 0) for qa in question_analytics.values()]
        consistency_score = 100 - (sum(hesitation_scores) / len(hesitation_scores)) if hesitation_scores else 0
        
        return {
            "activity_summary": dict(activity_counts),
            "navigation_pattern": {
                "forward_navigation": forward_nav,
                "backward_navigation": backward_nav,
                "total_navigation": len(navigation_activities)
            },
            "decision_confidence": round(decision_confidence, 2),
            "consistency_score": round(max(0, consistency_score), 2),
            "total_answer_changes": total_changes,
            "questions_flagged": activity_counts.get("question_flagged", 0)
        }
    
    def _calculate_performance_analytics(self, questions: List[Question], question_analytics: Dict) -> Dict[str, Any]:
        """Calculate performance analytics by categories and difficulty"""
        category_performance = defaultdict(lambda: {"correct": 0, "total": 0, "time_spent": 0})
        difficulty_performance = defaultdict(lambda: {"correct": 0, "total": 0, "time_spent": 0})
        
        for question in questions:
            # Get question analytics
            q_analytics = question_analytics.get(str(question.id), {})
            final_answer = q_analytics.get("final_answer")
            time_spent = q_analytics.get("time_spent", 0)
            
            # Check if answer is correct
            is_correct = False
            if final_answer and question.correct_answer_indices:
                final_answer_index = self._convert_letter_to_index(final_answer)
                if isinstance(question.correct_answer_indices, list):
                    is_correct = final_answer_index in question.correct_answer_indices
                elif isinstance(question.correct_answer_indices, int):
                    is_correct = final_answer_index == question.correct_answer_indices
                else:
                    is_correct = final_answer_index == int(question.correct_answer_indices)
            
            # Update category performance
            topics = question.topic_tags or ["General"]
            for topic in topics:
                category_performance[topic]["total"] += 1
                category_performance[topic]["time_spent"] += time_spent
                if is_correct:
                    category_performance[topic]["correct"] += 1
            
            # Update difficulty performance
            difficulty = question.difficulty_level.value if question.difficulty_level else "medium"
            difficulty_performance[difficulty]["total"] += 1
            difficulty_performance[difficulty]["time_spent"] += time_spent
            if is_correct:
                difficulty_performance[difficulty]["correct"] += 1
        
        # Calculate percentages
        for category in category_performance:
            total = category_performance[category]["total"]
            if total > 0:
                category_performance[category]["percentage"] = round((category_performance[category]["correct"] / total) * 100, 2)
                category_performance[category]["avg_time"] = round(category_performance[category]["time_spent"] / total, 2)
        
        for difficulty in difficulty_performance:
            total = difficulty_performance[difficulty]["total"]
            if total > 0:
                difficulty_performance[difficulty]["percentage"] = round((difficulty_performance[difficulty]["correct"] / total) * 100, 2)
                difficulty_performance[difficulty]["avg_time"] = round(difficulty_performance[difficulty]["time_spent"] / total, 2)
        
        return {
            "category_performance": dict(category_performance),
            "difficulty_performance": dict(difficulty_performance)
        }
    
    def _calculate_hesitation_score(self, time_spent: int, answer_changes: int, difficulty: DifficultyLevel) -> float:
        """Calculate hesitation score based on time and answer changes"""
        if time_spent == 0:
            return 0.0
        
        # Base expected time by difficulty
        expected_times = {
            DifficultyLevel.EASY: 30,
            DifficultyLevel.MEDIUM: 60,
            DifficultyLevel.HARD: 90
        }
        
        expected_time = expected_times.get(difficulty, 60)
        time_ratio = time_spent / expected_time
        
        # Calculate hesitation: more time + more changes = higher hesitation
        hesitation = (time_ratio * 0.7) + (answer_changes * 0.3)
        return min(100, hesitation * 20)  # Scale to 0-100
    
    def _analyze_pacing_phases(self, activities: List[TestActivity], total_time: int) -> Dict[str, Any]:
        """Analyze how time was distributed across test phases"""
        if not activities or total_time == 0:
            return {}
        
        # Divide test into phases (first 25%, middle 50%, last 25%)
        phase_1_end = total_time * 0.25
        phase_2_end = total_time * 0.75
        
        phase_times = {"phase_1": 0, "phase_2": 0, "phase_3": 0}
        
        for activity in activities:
            if activity.time_from_start <= phase_1_end:
                phase_times["phase_1"] += activity.time_on_question or 0
            elif activity.time_from_start <= phase_2_end:
                phase_times["phase_2"] += activity.time_on_question or 0
            else:
                phase_times["phase_3"] += activity.time_on_question or 0
        
        return {
            "beginning_25_percent": phase_times["phase_1"],
            "middle_50_percent": phase_times["phase_2"],
            "final_25_percent": phase_times["phase_3"],
            "pacing_consistency": self._calculate_pacing_consistency(phase_times)
        }
    
    def _calculate_pacing_consistency(self, phase_times: Dict[str, int]) -> float:
        """Calculate how consistent the pacing was throughout the test"""
        times = list(phase_times.values())
        if not times or max(times) == 0:
            return 100.0
        
        avg_time = sum(times) / len(times)
        variance = sum((t - avg_time) ** 2 for t in times) / len(times)
        consistency = max(0, 100 - (variance / avg_time * 10))
        return round(consistency, 2)
    
    def _convert_letter_to_index(self, letter: str) -> int:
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

    def _convert_index_to_letter(self, index: str) -> str:
        """Convert numeric index to letter (0->A, 1->B, etc.)"""
        try:
            return chr(65 + int(index))
        except (ValueError, TypeError):
            return index
    
    def _get_correct_answer_letter(self, question: Question) -> str:
        """Get correct answer as letter"""
        if not question.correct_answer_indices:
            return ""
        
        if isinstance(question.correct_answer_indices, list):
            return ", ".join([self._convert_index_to_letter(str(idx)) for idx in question.correct_answer_indices])
        else:
            return self._convert_index_to_letter(str(question.correct_answer_indices))
    
    def _save_analytics_to_db(self, attempt_id: int, question_analytics: Dict, time_analytics: Dict, 
                             behavioral_analytics: Dict, performance_analytics: Dict):
        """Save calculated analytics to database"""
        try:
            # Save or update TestAnalytics
            test_analytics = self.db.query(TestAnalytics).filter(TestAnalytics.attempt_id == attempt_id).first()
            
            if not test_analytics:
                test_analytics = TestAnalytics(attempt_id=attempt_id)
                self.db.add(test_analytics)
            
            # Update analytics data
            test_analytics.average_time_per_question = time_analytics.get("average_time_per_question", 0)
            test_analytics.fastest_question_time = time_analytics.get("fastest_question_time", 0)
            test_analytics.slowest_question_time = time_analytics.get("slowest_question_time", 0)
            test_analytics.total_answer_changes = behavioral_analytics.get("total_answer_changes", 0)
            test_analytics.questions_flagged = behavioral_analytics.get("questions_flagged", 0)
            test_analytics.decision_confidence = behavioral_analytics.get("decision_confidence", 0)
            test_analytics.consistency_score = behavioral_analytics.get("consistency_score", 0)
            test_analytics.category_performance = performance_analytics.get("category_performance", {})
            test_analytics.difficulty_performance = performance_analytics.get("difficulty_performance", {})
            test_analytics.time_distribution = time_analytics.get("time_distribution", {})
            test_analytics.navigation_pattern = behavioral_analytics.get("navigation_pattern", {})
            test_analytics.calculated_at = datetime.utcnow()
            
            # Save individual question analytics
            for question_id, q_analytics in question_analytics.items():
                question_analytics_record = self.db.query(QuestionAnalytics).filter(
                    QuestionAnalytics.attempt_id == attempt_id,
                    QuestionAnalytics.question_id == int(question_id)
                ).first()
                
                if not question_analytics_record:
                    question_analytics_record = QuestionAnalytics(
                        attempt_id=attempt_id,
                        question_id=int(question_id)
                    )
                    self.db.add(question_analytics_record)
                
                # Update question analytics
                question_analytics_record.total_time_spent = q_analytics.get("time_spent", 0)
                question_analytics_record.view_count = q_analytics.get("view_count", 0)
                question_analytics_record.answer_changes_count = q_analytics.get("answer_changes_count", 0)
                question_analytics_record.answer_history = q_analytics.get("answer_history", [])
                question_analytics_record.initial_answer = q_analytics.get("initial_answer")
                question_analytics_record.final_answer = q_analytics.get("final_answer")
                question_analytics_record.was_flagged = q_analytics.get("was_flagged", False)
                question_analytics_record.hesitation_score = q_analytics.get("hesitation_score", 0)
                
                if q_analytics.get("first_viewed_at"):
                    try:
                        question_analytics_record.first_viewed_at = datetime.fromisoformat(q_analytics["first_viewed_at"])
                    except:
                        pass
                
                if q_analytics.get("last_activity_at"):
                    try:
                        question_analytics_record.last_activity_at = datetime.fromisoformat(q_analytics["last_activity_at"])
                    except:
                        pass
            
            self.db.commit()
            logger.info(f"Analytics saved for attempt {attempt_id}")
            
        except Exception as e:
            logger.error(f"Error saving analytics for attempt {attempt_id}: {e}")
            self.db.rollback()


class ActivityTracker:
    """Service for tracking user activities during tests"""
    
    def __init__(self, db: Session):
        self.db = db
    
    def track_activity(self, attempt_id: int, activity_type: ActivityType, 
                      question_id: Optional[int] = None, activity_data: Optional[Dict] = None,
                      time_from_start: int = 0, time_on_question: Optional[int] = None) -> TestActivity:
        """Track a user activity during test"""
        try:
            activity = TestActivity(
                attempt_id=attempt_id,
                question_id=question_id,
                activity_type=activity_type,
                activity_data=activity_data,
                time_from_start=time_from_start,
                time_on_question=time_on_question,
                timestamp=datetime.utcnow()
            )
            
            self.db.add(activity)
            self.db.commit()
            
            logger.info(f"Activity tracked: {activity_type.value} for attempt {attempt_id}")
            return activity
            
        except Exception as e:
            logger.error(f"Error tracking activity: {e}")
            self.db.rollback()
            raise
    
    def get_attempt_activities(self, attempt_id: int) -> List[TestActivity]:
        """Get all activities for an attempt"""
        return self.db.query(TestActivity).filter(
            TestActivity.attempt_id == attempt_id
        ).order_by(TestActivity.timestamp).all()