"""
Admin API endpoints
"""

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Optional
from pydantic import BaseModel
import os
import secrets
import json
from datetime import datetime
from decimal import Decimal

from app.core.database import get_db
from app.core.security import get_current_active_admin
from app.models.user import User
from app.models.category import Category, Subject
from app.models.test import TestSeries, Test, Question, TestType, TestStatus, DifficultyLevel
from app.models.subscription import SubscriptionPlan, PlanDuration
from app.services.document_processor import document_processor
from app.services.vector_service import vector_service
from app.services.mcq_generator import mcq_generator
from app.services.fast_mcq_generator import fast_mcq_generator
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

router = APIRouter()


# Pydantic schemas with enhanced documentation
class CategoryCreate(BaseModel):
    name: str  # Example: "Class 12th", "NEET", "JEE Main", "CBSE Grade 10"
    slug: str  # URL-friendly version: "class-12th", "neet-2024", "jee-main" (lowercase, hyphens, no spaces)
    description: Optional[str] = None  # Example: "CBSE Class 12 examination preparation materials and practice tests"
    icon_url: Optional[str] = None  # Optional URL to category icon/image
    
    class Config:
        schema_extra = {
            "example": {
                "name": "Class 12th Physics",
                "slug": "class-12th-physics",
                "description": "Complete NCERT Class 12 Physics curriculum with chapter-wise tests and practice questions",
                "icon_url": "https://example.com/physics-icon.png"
            }
        }


class SubjectCreate(BaseModel):
    category_id: int  # ID of the parent category (e.g., 1 for "Class 12th")
    name: str  # Example: "Physics", "Chemistry", "Mathematics", "Biology"
    slug: str  # URL-friendly: "physics", "chemistry", "mathematics" (lowercase, hyphens)
    description: Optional[str] = None  # Example: "Covers mechanics, electricity, magnetism, optics, and modern physics"
    
    class Config:
        schema_extra = {
            "example": {
                "category_id": 1,
                "name": "Physics",
                "slug": "physics",
                "description": "Complete physics curriculum including mechanics, thermodynamics, electricity, magnetism, optics, and modern physics"
            }
        }


class TestSeriesCreate(BaseModel):
    subject_id: int  # ID of the parent subject (e.g., 1 for "Physics")
    name: str  # Example: "Chapter 1 - Electric Charges", "Unit Test 1", "Mock Test Series"
    slug: str  # URL-friendly: "chapter-1-electric-charges", "unit-test-1" (lowercase, hyphens)
    description: Optional[str] = None  # Example: "Covers Coulomb's law, electric field, Gauss theorem, and electrostatic potential"
    is_free: bool = False  # Set to True for free test series, False for premium content
    
    class Config:
        schema_extra = {
            "example": {
                "subject_id": 1,
                "name": "Chapter 1 - Electric Charges and Fields",
                "slug": "chapter-1-electric-charges-fields",
                "description": "Comprehensive test series covering electric charges, Coulomb's law, electric field, electric flux, and Gauss's theorem",
                "is_free": False
            }
        }


class TestGenerateResponse(BaseModel):
    test_id: int
    test_name: str
    total_questions: int
    questions: List[dict]
    message: str


# Subscription Plan Management Schemas
class SubscriptionPlanCreate(BaseModel):
    category_id: int
    name: str  # e.g., "NEET Premium Monthly", "JEE Basic Free"
    description: Optional[str] = None
    duration: PlanDuration  # weekly, monthly, quarterly, yearly
    duration_days: int
    price: float = 0.0  # Set to 0.0 for free plans
    original_price: Optional[float] = None  # For showing discounts
    discount_percentage: int = 0
    features: List[str] = []  # List of features included
    max_test_attempts: int = -1  # -1 = unlimited
    chatbot_query_limit: int = 100
    is_active: bool = True
    is_featured: bool = False  # Highlight popular plans
    
    class Config:
        schema_extra = {
            "example": {
                "category_id": 1,
                "name": "NEET Premium Monthly",
                "description": "Complete NEET preparation with all features",
                "duration": "monthly",
                "duration_days": 30,
                "price": 999.0,
                "original_price": 1299.0,
                "discount_percentage": 23,
                "features": ["All subjects", "Live tests", "Performance analytics", "Doubt solving"],
                "max_test_attempts": -1,
                "chatbot_query_limit": 500,
                "is_active": True,
                "is_featured": True
            }
        }


class SubscriptionPlanUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    duration: Optional[PlanDuration] = None
    duration_days: Optional[int] = None
    price: Optional[float] = None
    original_price: Optional[float] = None
    discount_percentage: Optional[int] = None
    features: Optional[List[str]] = None
    max_test_attempts: Optional[int] = None
    chatbot_query_limit: Optional[int] = None
    is_active: Optional[bool] = None
    is_featured: Optional[bool] = None


class SubscriptionPlanResponse(BaseModel):
    id: int
    category_id: int
    category_name: Optional[str] = None
    name: str
    description: Optional[str] = None
    duration: str
    duration_days: int
    price: float
    original_price: Optional[float] = None
    discount_percentage: int
    features: List[str]
    max_test_attempts: int
    chatbot_query_limit: int
    is_active: bool
    is_featured: bool
    is_free: bool  # Computed field: True if price == 0
    created_at: datetime
    updated_at: datetime


@router.post("/categories", status_code=201)
async def create_category(
    category: CategoryCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Create a new exam category
    
    Categories are the top-level organizational units (e.g., "Class 12th", "NEET", "JEE Main")
    
    Field Guidelines:
    - **name**: Human-readable category name (e.g., "Class 12th Physics", "NEET 2024")
    - **slug**: URL-friendly identifier (lowercase, hyphens, no spaces - e.g., "class-12th-physics")
    - **description**: Brief explanation of what this category covers
    - **icon_url**: Optional URL to category icon (leave empty if not needed)
    
    Example Categories:
    - Academic: "Class 10th", "Class 12th", "Graduation"
    - Competitive: "NEET", "JEE Main", "JEE Advanced", "UPSC"
    - Professional: "Banking Exams", "Railway Exams", "SSC"
    """
    
    # Check if slug exists
    existing = db.query(Category).filter(Category.slug == category.slug).first()
    if existing:
        raise HTTPException(status_code=400, detail="Category slug already exists")
    
    new_category = Category(
        name=category.name,
        slug=category.slug,
        description=category.description,
        icon_url=category.icon_url,
        created_by=current_admin.id
    )
    
    db.add(new_category)
    db.commit()
    db.refresh(new_category)
    
    return {
        "message": "Category created successfully",
        "category": {
            "id": new_category.id,
            "name": new_category.name,
            "slug": new_category.slug
        }
    }


@router.get("/categories")
async def get_all_categories(
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Get all categories (admin view - includes inactive)"""
    categories = db.query(Category).all()
    
    result = []
    for category in categories:
        subjects_count = db.query(Subject).filter(Subject.category_id == category.id).count()
        result.append({
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
            "description": category.description,
            "icon": category.icon_url,
            "is_active": category.is_active,
            "subjects_count": subjects_count,
            "created_at": category.created_at.isoformat() if category.created_at else None
        })
    
    return result


@router.put("/categories/{category_id}")
async def update_category(
    category_id: int,
    category_data: CategoryCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Update a category"""
    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    # Check if new slug conflicts with another category
    if category_data.slug != category.slug:
        existing = db.query(Category).filter(
            Category.slug == category_data.slug,
            Category.id != category_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="Category slug already exists")
    
    category.name = category_data.name
    category.slug = category_data.slug
    category.description = category_data.description
    category.icon_url = category_data.icon_url
    
    db.commit()
    db.refresh(category)
    
    return {
        "message": "Category updated successfully",
        "category": {
            "id": category.id,
            "name": category.name,
            "slug": category.slug
        }
    }


@router.delete("/categories/{category_id}")
async def delete_category(
    category_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Delete a category"""
    from sqlalchemy import text
    
    try:
        # Use raw SQL to avoid enum conversion issues
        # First check if category exists
        result = db.execute(text("SELECT id, name FROM categories WHERE id = :id"), {"id": category_id})
        category = result.fetchone()
        
        if not category:
            raise HTTPException(status_code=404, detail="Category not found")
        
        # Check if category has subjects using raw SQL
        result = db.execute(text("SELECT COUNT(*) FROM subjects WHERE category_id = :id"), {"id": category_id})
        subjects_count = result.fetchone()[0]
        
        if subjects_count > 0:
            raise HTTPException(
                status_code=400, 
                detail=f"Cannot delete category with {subjects_count} subjects. Delete subjects first."
            )
        
        # Delete the category using raw SQL to avoid enum issues during cascade
        db.execute(text("DELETE FROM categories WHERE id = :id"), {"id": category_id})
        db.commit()
        
        return {"message": "Category deleted successfully"}
        
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Error deleting category {category_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete category: {str(e)}")


@router.post("/subjects", status_code=201)
async def create_subject(
    subject: SubjectCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Create a new subject under a category
    
    Subjects are the second-level organizational units within categories
    
    Field Guidelines:
    - **category_id**: Select the parent category (use GET /categories to see available options)
    - **name**: Subject name (e.g., "Physics", "Chemistry", "Mathematics", "Biology")
    - **slug**: URL-friendly identifier (lowercase, hyphens - e.g., "physics", "organic-chemistry")
    - **description**: What topics/chapters this subject covers
    
    Example Subjects:
    - For "Class 12th": Physics, Chemistry, Mathematics, Biology, English
    - For "NEET": Physics, Chemistry, Biology (Botany), Biology (Zoology)
    - For "JEE Main": Physics, Chemistry, Mathematics
    - For "Banking": Quantitative Aptitude, Reasoning, English, General Knowledge
    """
    
    # Verify category exists
    category = db.query(Category).filter(Category.id == subject.category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    new_subject = Subject(
        category_id=subject.category_id,
        name=subject.name,
        slug=subject.slug,
        description=subject.description,
        created_by=current_admin.id
    )
    
    db.add(new_subject)
    db.commit()
    db.refresh(new_subject)
    
    return {
        "message": "Subject created successfully",
        "subject": {
            "id": new_subject.id,
            "name": new_subject.name,
            "category_id": new_subject.category_id
        }
    }


@router.get("/subjects")
async def get_all_subjects(
    category_id: Optional[int] = None,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Get all subjects, optionally filtered by category"""
    query = db.query(Subject)
    
    if category_id:
        query = query.filter(Subject.category_id == category_id)
    
    subjects = query.all()
    
    result = []
    for subject in subjects:
        result.append({
            "id": subject.id,
            "category_id": subject.category_id,
            "name": subject.name,
            "slug": subject.slug,
            "description": subject.description,
            "is_active": subject.is_active,
            "created_at": subject.created_at.isoformat() if subject.created_at else None
        })
    
    return result


@router.put("/subjects/{subject_id}")
async def update_subject(
    subject_id: int,
    subject_data: SubjectCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Update a subject"""
    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subject:
        raise HTTPException(status_code=404, detail="Subject not found")
    
    # Verify category exists
    category = db.query(Category).filter(Category.id == subject_data.category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    subject.category_id = subject_data.category_id
    subject.name = subject_data.name
    subject.slug = subject_data.slug
    subject.description = subject_data.description
    
    db.commit()
    db.refresh(subject)
    
    return {
        "message": "Subject updated successfully",
        "subject": {
            "id": subject.id,
            "name": subject.name,
            "category_id": subject.category_id
        }
    }


@router.delete("/subjects/{subject_id}")
async def delete_subject(
    subject_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Delete a subject"""
    subject = db.query(Subject).filter(Subject.id == subject_id).first()
    if not subject:
        raise HTTPException(status_code=404, detail="Subject not found")
    
    db.delete(subject)
    db.commit()
    
    return {"message": "Subject deleted successfully"}


# ========== TEST SERIES MANAGEMENT ==========

@router.post("/test-series", status_code=201)
async def create_test_series(
    test_series: TestSeriesCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Create a new test series under a subject
    
    Test series are collections of tests/quizzes within a subject
    
    Field Guidelines:
    - **subject_id**: Select the parent subject (use GET /subjects to see available options)
    - **name**: Descriptive test series name (e.g., "Chapter 1 - Electric Charges", "Mock Test Series 1")
    - **slug**: URL-friendly identifier (lowercase, hyphens - e.g., "chapter-1-electric-charges")
    - **description**: What specific topics/concepts this test series covers
    - **is_free**: Set to true for free content, false for premium/paid content
    
    Example Test Series:
    - Chapter-wise: "Chapter 1 - Kinematics", "Chapter 2 - Newton's Laws"
    - Topic-wise: "Organic Chemistry Basics", "Coordinate Geometry"
    - Test Types: "Weekly Mock Tests", "Previous Year Questions", "Concept Check Tests"
    - Difficulty-based: "Foundation Level Tests", "Advanced Problem Solving"
    """
    
    # Verify subject exists
    subject = db.query(Subject).filter(Subject.id == test_series.subject_id).first()
    if not subject:
        raise HTTPException(status_code=404, detail="Subject not found")
    
    # Check if slug exists
    existing = db.query(TestSeries).filter(TestSeries.slug == test_series.slug).first()
    if existing:
        raise HTTPException(status_code=400, detail="Test series slug already exists")
    
    new_test_series = TestSeries(
        subject_id=test_series.subject_id,
        name=test_series.name,
        slug=test_series.slug,
        description=test_series.description,
        is_free=test_series.is_free,
        created_by=current_admin.id
    )
    
    db.add(new_test_series)
    db.commit()
    db.refresh(new_test_series)
    
    return {
        "message": "Test series created successfully",
        "test_series": {
            "id": new_test_series.id,
            "name": new_test_series.name,
            "slug": new_test_series.slug,
            "subject_id": new_test_series.subject_id
        }
    }


@router.get("/test-series")
async def get_all_test_series(
    subject_id: Optional[int] = None,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Get all test series, optionally filtered by subject"""
    query = db.query(TestSeries)
    
    if subject_id:
        query = query.filter(TestSeries.subject_id == subject_id)
    
    test_series = query.all()
    
    result = []
    for ts in test_series:
        tests_count = db.query(Test).filter(Test.test_series_id == ts.id).count()
        result.append({
            "id": ts.id,
            "subject_id": ts.subject_id,
            "name": ts.name,
            "slug": ts.slug,
            "description": ts.description,
            "is_free": ts.is_free,
            "is_active": ts.is_active,
            "tests_count": tests_count,
            "created_at": ts.created_at.isoformat() if ts.created_at else None
        })
    
    return result


@router.put("/test-series/{test_series_id}")
async def update_test_series(
    test_series_id: int,
    test_series_data: TestSeriesCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Update a test series"""
    test_series = db.query(TestSeries).filter(TestSeries.id == test_series_id).first()
    if not test_series:
        raise HTTPException(status_code=404, detail="Test series not found")
    
    # Verify subject exists
    subject = db.query(Subject).filter(Subject.id == test_series_data.subject_id).first()
    if not subject:
        raise HTTPException(status_code=404, detail="Subject not found")
    
    # Check if new slug conflicts
    if test_series_data.slug != test_series.slug:
        existing = db.query(TestSeries).filter(
            TestSeries.slug == test_series_data.slug,
            TestSeries.id != test_series_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="Test series slug already exists")
    
    test_series.subject_id = test_series_data.subject_id
    test_series.name = test_series_data.name
    test_series.slug = test_series_data.slug
    test_series.description = test_series_data.description
    test_series.is_free = test_series_data.is_free
    
    db.commit()
    db.refresh(test_series)
    
    return {
        "message": "Test series updated successfully",
        "test_series": {
            "id": test_series.id,
            "name": test_series.name,
            "slug": test_series.slug
        }
    }


@router.delete("/test-series/{test_series_id}")
async def delete_test_series(
    test_series_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Delete a test series"""
    test_series = db.query(TestSeries).filter(TestSeries.id == test_series_id).first()
    if not test_series:
        raise HTTPException(status_code=404, detail="Test series not found")
    
    # Check if test series has tests
    tests_count = db.query(Test).filter(Test.test_series_id == test_series_id).count()
    if tests_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete test series with {tests_count} tests. Delete tests first."
        )
    
    db.delete(test_series)
    db.commit()
    
    return {"message": "Test series deleted successfully"}


# ========== TEST GENERATION ==========

@router.post("/tests/generate", response_model=TestGenerateResponse)
async def generate_test_from_document(
    file: UploadFile = File(...),
    test_series_id: int = Form(...),
    test_name: str = Form(...),
    num_questions: int = Form(10),
    difficulty_level: str = Form("medium"),
    topic_scope: str = Form("comprehensive"),
    duration_minutes: int = Form(60),
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Generate a test with MCQs from uploaded document
    Supports both scanned and digital documents
    """
    
    # Verify test series exists
    test_series = db.query(TestSeries).filter(TestSeries.id == test_series_id).first()
    if not test_series:
        raise HTTPException(status_code=404, detail="Test series not found")
    
    # Save uploaded file
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    file_extension = os.path.splitext(file.filename)[1]
    unique_filename = f"{secrets.token_hex(8)}_{file.filename}"
    file_path = os.path.join(settings.UPLOAD_DIR, unique_filename)
    
    try:
        # Save file
        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)
        
        # Process document
        doc_result = document_processor.process_document(
            file_path,
            extract_images=True,
            extract_tables=True
        )
        
        # Create vector collection
        collection_name = f"test_{secrets.token_hex(8)}"
        vector_service.create_collection(collection_name)
        
        # Chunk and store text
        chunks = document_processor.chunk_text_intelligently(doc_result["text"])
        vector_service.add_documents(
            collection_name=collection_name,
            documents=chunks
        )
        
        # Generate MCQs
        questions = mcq_generator.generate_from_document(
            collection_name=collection_name,
            query_scope=topic_scope,
            num_questions=num_questions,
            difficulty_level=difficulty_level
        )
        
        # Create test
        new_test = Test(
            test_series_id=test_series_id,
            name=test_name,
            slug=test_name.lower().replace(" ", "-"),
            test_type=TestType.PRACTICE,
            status=TestStatus.DRAFT,
            duration_minutes=duration_minutes,
            total_marks=len(questions),
            vector_collection_name=collection_name,
            created_by=current_admin.id
        )
        
        db.add(new_test)
        db.flush()
        
        # Create questions
        for i, q_data in enumerate(questions):
            question = Question(
                test_id=new_test.id,
                question_text=q_data["question"],
                question_type=q_data.get("question_type", "single_choice"),
                difficulty_level=DifficultyLevel(q_data.get("difficulty_level", "medium")),
                options=q_data["options"],
                correct_answer_indices=[q_data["correct_answer_index"]],
                explanation=q_data.get("explanation", ""),
                marks=q_data.get("marks", 1),
                question_number=i + 1,
                topic_tags=q_data.get("topic_tags", [])
            )
            db.add(question)
        
        db.commit()
        db.refresh(new_test)
        
        return {
            "test_id": new_test.id,
            "test_name": new_test.name,
            "total_questions": len(questions),
            "questions": questions,
            "message": f"Successfully generated {len(questions)} questions"
        }
        
    except Exception as e:
        db.rollback()
        # Cleanup
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Error generating test: {str(e)}")
    finally:
        # Cleanup uploaded file
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass


@router.post("/tests/generate-fast", response_model=TestGenerateResponse)
async def generate_test_fast(
    file: UploadFile = File(...),
    test_series_id: int = Form(...),
    test_name: str = Form(...),
    num_questions: int = Form(10),
    difficulty_level: str = Form("medium"),
    topic_scope: str = Form("comprehensive"),
    duration_minutes: int = Form(60),
    specific_pages: Optional[str] = Form(None),
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    ⚡ FAST test generation using AI from PDF documents
    
    Upload a PDF and automatically generate MCQ tests with AI
    
    Form Field Guidelines:
    - **file**: Upload PDF document (digital PDFs work best, max 50MB)
    - **test_series_id**: Select parent test series (use GET /test-series to see options)
    - **test_name**: Name for the generated test (e.g., "Chapter 1 Practice Test")
    - **num_questions**: Number of questions to generate (recommended: 10-30)
    - **difficulty_level**: Choose from "easy", "medium", or "hard"
    - **topic_scope**: Either "comprehensive" for full coverage or specific topic name
    - **duration_minutes**: Test time limit in minutes (typically 1-2 minutes per question)
    - **specific_pages**: Page range to focus on (e.g., "1-50" for pages 1 to 50, leave empty for full document)
    
    Page Range Examples:
    - "1-50" = Pages 1 to 50 only
    - "10,15,20-25" = Pages 10, 15, and 20 to 25
    - Leave empty = Use entire document
    
    Tips for Best Results:
    - Use clear, text-based PDFs (not scanned images)
    - Specify page ranges for chapter-specific tests
    - Choose appropriate difficulty level for your audience
    - Use descriptive test names for better organization
    """
    
    # 🔍 ENHANCED BACKEND DEBUGGING - Log received parameters
    logger.info("=" * 50)
    logger.info("🚨 BACKEND DEBUGGING: generate_test_fast called")
    logger.info(f"🔍 Received file: {file.filename if file else 'NULL'}, size: {file.size if file else 'NULL'}")
    logger.info(f"🔍 Received test_series_id: {test_series_id} (type: {type(test_series_id)})")
    logger.info(f"🔍 Received test_name: '{test_name}' (type: {type(test_name)})")
    logger.info(f"🔍 Received num_questions: {num_questions} (type: {type(num_questions)})")
    logger.info(f"🔍 Received difficulty_level: '{difficulty_level}' (type: {type(difficulty_level)})")
    logger.info(f"🔍 Received topic_scope: '{topic_scope}' (type: {type(topic_scope)})")
    logger.info(f"🔍 Received duration_minutes: {duration_minutes} (type: {type(duration_minutes)})")
    logger.info(f"🔍 Received specific_pages: '{specific_pages}' (type: {type(specific_pages)})")
    logger.info(f"🔍 Current admin: {current_admin.username if current_admin else 'NULL'}")
    logger.info("=" * 50)
    
    # Verify test series exists
    test_series = db.query(TestSeries).filter(TestSeries.id == test_series_id).first()
    if not test_series:
        raise HTTPException(status_code=404, detail="Test series not found")
    
    # Save uploaded file
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    file_extension = os.path.splitext(file.filename)[1]
    
    if file_extension.lower() != '.pdf':
        raise HTTPException(status_code=400, detail="Only PDF files are supported")
    
    unique_filename = f"{secrets.token_hex(8)}_{file.filename}"
    file_path = os.path.join(settings.UPLOAD_DIR, unique_filename)
    collection_name = None
    
    try:
        # Save file
        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)
        
        logger.info(f"Processing PDF: {file.filename}")
        
        # Generate test using fast pipeline
        questions, collection_name = fast_mcq_generator.generate_test_from_pdf(
            pdf_path=file_path,
            num_questions=num_questions,
            difficulty_level=difficulty_level,
            topic_scope=topic_scope,
            specific_pages=specific_pages
        )
        
        logger.info(f"Generated {len(questions)} questions")
        
        # Create test
        new_test = Test(
            test_series_id=test_series_id,
            name=test_name,
            slug=test_name.lower().replace(" ", "-").replace("_", "-"),
            test_type=TestType.PRACTICE,
            status=TestStatus.ACTIVE,
            duration_minutes=duration_minutes,
            total_marks=len(questions),
            vector_collection_name=collection_name,
            created_by=current_admin.id
        )
        
        db.add(new_test)
        db.flush()
        
        # Create questions
        for i, q_data in enumerate(questions):
            question = Question(
                test_id=new_test.id,
                question_text=q_data["question"],
                question_type="single_choice",
                difficulty_level=DifficultyLevel(difficulty_level.lower()),
                options=q_data["options"],
                correct_answer_indices=[q_data["correct_answer_index"]],
                explanation=q_data.get("explanation", ""),
                marks=1,
                question_number=i + 1,
                topic_tags=[]
            )
            db.add(question)
        
        db.commit()
        db.refresh(new_test)
        
        logger.info(f"✅ Test created successfully: {new_test.id}")
        
        return {
            "test_id": new_test.id,
            "test_name": new_test.name,
            "total_questions": len(questions),
            "questions": questions,
            "message": f"⚡ Fast generation: Created {len(questions)} questions in seconds!"
        }
        
    except Exception as e:
        db.rollback()
        
        # Cleanup vector collection
        if collection_name:
            try:
                fast_mcq_generator.delete_collection(collection_name)
            except:
                pass
        
        logger.error(f"Fast test generation error: {e}")
        raise HTTPException(status_code=500, detail=f"Error generating test: {str(e)}")
        
    finally:
        # Cleanup uploaded file
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except:
                pass


@router.get("/tests")
async def get_all_tests(
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Get all tests with question counts"""
    tests = db.query(Test).all()
    
    result = []
    for test in tests:
        question_count = db.query(Question).filter(Question.test_id == test.id).count()
        result.append({
            "id": test.id,
            "name": test.name,
            "test_type": test.test_type.value,
            "status": test.status.value,
            "duration_minutes": test.duration_minutes,
            "total_marks": test.total_marks,
            "question_count": question_count,
            "created_at": test.created_at
        })
    
    return {"tests": result}


@router.put("/tests/{test_id}/publish")
async def publish_test(
    test_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Publish a test (make it active)"""
    
    test = db.query(Test).filter(Test.id == test_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="Test not found")
    
    test.status = TestStatus.ACTIVE
    db.commit()
    
    return {"message": "Test published successfully"}


@router.delete("/tests/{test_id}")
async def delete_test(
    test_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Delete a test and its questions"""
    
    test = db.query(Test).filter(Test.id == test_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="Test not found")
    
    # Delete vector collection
    if test.vector_collection_name:
        try:
            vector_service.delete_collection(test.vector_collection_name)
        except:
            pass
    
    # Delete test (questions will cascade delete)
    db.delete(test)
    db.commit()
    
    return {"message": "Test deleted successfully"}


@router.put("/tests/{test_id}")
async def update_test(
    test_id: int,
    test_data: dict,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Update test details"""
    test = db.query(Test).filter(Test.id == test_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="Test not found")
    
    # Update fields
    if "name" in test_data:
        test.name = test_data["name"]
    if "duration_minutes" in test_data:
        test.duration_minutes = test_data["duration_minutes"]
    if "total_marks" in test_data:
        test.total_marks = test_data["total_marks"]
    if "is_free" in test_data:
        test.is_free = test_data["is_free"]
    
    db.commit()
    db.refresh(test)
    
    return {"message": "Test updated successfully", "test": {"id": test.id, "name": test.name}}


# User Management Endpoints
class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    status: Optional[str] = None


@router.get("/users")
async def get_all_users(
    skip: int = 0,
    limit: int = 100,
    search: Optional[str] = None,
    role: Optional[str] = None,
    status: Optional[str] = None,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Get all users with filters"""
    query = db.query(User)
    
    if search:
        query = query.filter(
            (User.username.ilike(f"%{search}%")) |
            (User.email.ilike(f"%{search}%")) |
            (User.full_name.ilike(f"%{search}%"))
        )
    
    if role:
        query = query.filter(User.role == role)
    
    if status:
        query = query.filter(User.status == status)
    
    total = query.count()
    users = query.offset(skip).limit(limit).all()
    
    result = []
    for user in users:
        result.append({
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role.value if hasattr(user.role, 'value') else user.role,
            "status": user.status.value if hasattr(user.status, 'value') else user.status,
            "total_points": user.total_points,
            "current_streak": user.current_streak,
            "created_at": user.created_at.isoformat() if user.created_at else None
        })
    
    return {"total": total, "users": result}


@router.put("/users/{user_id}")
async def update_user(
    user_id: int,
    user_data: UserUpdate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Update user details (admin only)"""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Update fields
    if user_data.full_name:
        user.full_name = user_data.full_name
    if user_data.email:
        # Check email uniqueness
        existing = db.query(User).filter(User.email == user_data.email, User.id != user_id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Email already in use")
        user.email = user_data.email
    if user_data.role:
        user.role = user_data.role
    if user_data.status:
        user.status = user_data.status
    
    db.commit()
    db.refresh(user)
    
    return {"message": "User updated successfully", "user": {"id": user.id, "username": user.username}}


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Delete a user (admin only)"""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Prevent deleting yourself
    if user.id == current_admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")
    
    db.delete(user)
    db.commit()
    
    return {"message": "User deleted successfully"}


# ================================
# 💳 SUBSCRIPTION PLAN MANAGEMENT
# ================================

@router.get("/subscription-plans", response_model=List[SubscriptionPlanResponse])
async def get_all_subscription_plans(
    category_id: Optional[int] = None,
    is_active: Optional[bool] = None,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Get all subscription plans (admin view - includes inactive plans)
    
    Query Parameters:
    - category_id: Filter by specific category
    - is_active: Filter by active/inactive status
    """
    from sqlalchemy import text
    import json
    
    # Use raw SQL to avoid enum issues
    base_query = """
    SELECT 
        sp.id, sp.category_id, sp.name, sp.description, sp.duration, 
        sp.duration_days, sp.price, sp.original_price, sp.discount_percentage,
        sp.features, sp.max_test_attempts, sp.chatbot_query_limit,
        sp.is_active, sp.is_featured, sp.created_at, sp.updated_at,
        c.name as category_name
    FROM subscription_plans sp
    LEFT JOIN categories c ON sp.category_id = c.id
    WHERE 1=1
    """
    
    params = {}
    if category_id:
        base_query += " AND sp.category_id = :category_id"
        params["category_id"] = category_id
    
    if is_active is not None:
        base_query += " AND sp.is_active = :is_active"
        params["is_active"] = is_active
    
    result = db.execute(text(base_query), params).fetchall()
    
    response_plans = []
    for row in result:
        # Parse features JSON
        features = []
        if row[9]:  # features column
            try:
                if isinstance(row[9], str):
                    features = json.loads(row[9])
                elif isinstance(row[9], list):
                    features = row[9]
            except (json.JSONDecodeError, TypeError):
                features = []
        
        response_plans.append(SubscriptionPlanResponse(
            id=row[0],
            category_id=row[1],
            category_name=row[16],  # category_name from join
            name=row[2],
            description=row[3],
            duration=row[4],  # Raw string value
            duration_days=row[5],
            price=float(row[6]) if row[6] else 0.0,
            original_price=float(row[7]) if row[7] else None,
            discount_percentage=row[8],
            features=features,
            max_test_attempts=row[10],
            chatbot_query_limit=row[11],
            is_active=bool(row[12]),
            is_featured=bool(row[13]),
            is_free=(float(row[6]) if row[6] else 0.0) == 0.0,
            created_at=row[14],
            updated_at=row[15]
        ))
    
    return response_plans


@router.post("/subscription-plans", status_code=201, response_model=SubscriptionPlanResponse)
async def create_subscription_plan(
    plan_data: SubscriptionPlanCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Create a new subscription plan
    
    Features:
    - Set price to 0.0 for free plans
    - Automatic discount percentage calculation
    - JSON features array storage
    - Category validation
    """
    
    # Validate category exists
    category = db.query(Category).filter(Category.id == plan_data.category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    # Calculate discount percentage automatically if original_price is provided
    discount_percentage = plan_data.discount_percentage
    if plan_data.original_price and plan_data.original_price > plan_data.price:
        discount_percentage = int(((plan_data.original_price - plan_data.price) / plan_data.original_price) * 100)
    
    # Convert features list to JSON string
    features_json = ""
    if plan_data.features:
        import json
        features_json = json.dumps(plan_data.features)
    
    # Create new subscription plan
    new_plan = SubscriptionPlan(
        category_id=plan_data.category_id,
        name=plan_data.name,
        description=plan_data.description,
        duration=plan_data.duration,
        duration_days=plan_data.duration_days,
        price=plan_data.price,
        original_price=plan_data.original_price,
        discount_percentage=discount_percentage,
        features=features_json,
        max_test_attempts=plan_data.max_test_attempts,
        chatbot_query_limit=plan_data.chatbot_query_limit,
        is_active=plan_data.is_active,
        is_featured=plan_data.is_featured,
        created_by=current_admin.id
    )
    
    db.add(new_plan)
    db.commit()
    db.refresh(new_plan)
    
    # Return formatted response
    features = []
    if new_plan.features:
        try:
            import json
            features = json.loads(new_plan.features)
        except:
            features = []
    
    return SubscriptionPlanResponse(
        id=new_plan.id,
        category_id=new_plan.category_id,
        category_name=category.name,
        name=new_plan.name,
        description=new_plan.description,
        duration=new_plan.duration.value,
        duration_days=new_plan.duration_days,
        price=float(new_plan.price) if new_plan.price else 0.0,
        original_price=float(new_plan.original_price) if new_plan.original_price else None,
        discount_percentage=new_plan.discount_percentage,
        features=features,
        max_test_attempts=new_plan.max_test_attempts,
        chatbot_query_limit=new_plan.chatbot_query_limit,
        is_active=new_plan.is_active,
        is_featured=new_plan.is_featured,
        is_free=(float(new_plan.price) if new_plan.price else 0.0) == 0.0,
        created_at=new_plan.created_at,
        updated_at=new_plan.updated_at
    )


@router.get("/subscription-plans/{plan_id}", response_model=SubscriptionPlanResponse)
async def get_subscription_plan(
    plan_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Get a specific subscription plan by ID"""
    
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    
    # Get category name
    category_name = None
    if plan.category:
        category_name = plan.category.name
    
    # Parse features JSON
    features = []
    if plan.features:
        try:
            import json
            features = json.loads(plan.features) if isinstance(plan.features, str) else plan.features
        except:
            features = []
    
    return SubscriptionPlanResponse(
        id=plan.id,
        category_id=plan.category_id,
        category_name=category_name,
        name=plan.name,
        description=plan.description,
        duration=plan.duration.value,
        duration_days=plan.duration_days,
        price=float(plan.price),
        original_price=float(plan.original_price) if plan.original_price else None,
        discount_percentage=plan.discount_percentage,
        features=features,
        max_test_attempts=plan.max_test_attempts,
        chatbot_query_limit=plan.chatbot_query_limit,
        is_active=plan.is_active,
        is_featured=plan.is_featured,
        is_free=float(plan.price) == 0.0,
        created_at=plan.created_at,
        updated_at=plan.updated_at
    )


@router.put("/subscription-plans/{plan_id}", response_model=SubscriptionPlanResponse)
async def update_subscription_plan(
    plan_id: int,
    plan_data: SubscriptionPlanUpdate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Update a subscription plan
    
    Features:
    - Update any field including price (set to 0.0 for free)
    - Automatic discount percentage recalculation
    - Partial updates supported
    """
    
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    
    # Update fields if provided
    update_data = plan_data.dict(exclude_unset=True)
    
    for field, value in update_data.items():
        if field == "features" and value:
            # Convert features list to JSON string
            import json
            setattr(plan, field, json.dumps(value))
        else:
            setattr(plan, field, value)
    
    # Recalculate discount percentage if price or original_price changed
    if "price" in update_data or "original_price" in update_data:
        if plan.original_price and plan.original_price > plan.price:
            plan.discount_percentage = int(((plan.original_price - plan.price) / plan.original_price) * 100)
        else:
            plan.discount_percentage = 0
    
    plan.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(plan)
    
    # Get category name
    category_name = None
    if plan.category:
        category_name = plan.category.name
    
    # Parse features JSON
    features = []
    if plan.features:
        try:
            import json
            features = json.loads(plan.features) if isinstance(plan.features, str) else plan.features
        except:
            features = []
    
    return SubscriptionPlanResponse(
        id=plan.id,
        category_id=plan.category_id,
        category_name=category_name,
        name=plan.name,
        description=plan.description,
        duration=plan.duration.value,
        duration_days=plan.duration_days,
        price=float(plan.price),
        original_price=float(plan.original_price) if plan.original_price else None,
        discount_percentage=plan.discount_percentage,
        features=features,
        max_test_attempts=plan.max_test_attempts,
        chatbot_query_limit=plan.chatbot_query_limit,
        is_active=plan.is_active,
        is_featured=plan.is_featured,
        is_free=float(plan.price) == 0.0,
        created_at=plan.created_at,
        updated_at=plan.updated_at
    )


@router.delete("/subscription-plans/{plan_id}")
async def delete_subscription_plan(
    plan_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Delete a subscription plan
    
    Note: This will affect users with active subscriptions.
    Consider deactivating instead of deleting.
    """
    
    plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    
    # Check if there are active subscriptions
    from app.models.subscription import UserSubscription, SubscriptionStatus
    active_subscriptions = db.query(UserSubscription).filter(
        UserSubscription.plan_id == plan_id,
        UserSubscription.status == SubscriptionStatus.ACTIVE
    ).count()
    
    if active_subscriptions > 0:
        raise HTTPException(
            status_code=400, 
            detail=f"Cannot delete plan with {active_subscriptions} active subscriptions. Consider deactivating instead."
        )
    
    db.delete(plan)
    db.commit()
    
    return {"message": "Subscription plan deleted successfully"}


@router.patch("/subscription-plans/{plan_id}/toggle")
async def toggle_subscription_plan(
    plan_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Toggle subscription plan active status (enable/disable)"""
    
    # Use raw SQL to avoid enum conversion issues
    result = db.execute(text("""
        SELECT id, is_active FROM subscription_plans WHERE id = :plan_id
    """), {"plan_id": plan_id}).fetchone()
    
    if not result:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    
    # Toggle is_active status
    new_status = not bool(result.is_active)
    db.execute(text("""
        UPDATE subscription_plans 
        SET is_active = :new_status, updated_at = CURRENT_TIMESTAMP 
        WHERE id = :plan_id
    """), {
        "plan_id": plan_id,
        "new_status": new_status
    })
    
    db.commit()
    
    status = "activated" if plan.is_active else "deactivated"
    return {
        "message": f"Subscription plan {status} successfully",
        "plan_id": plan.id,
        "is_active": plan.is_active
    }


@router.post("/subscription-plans/{plan_id}/duplicate")
async def duplicate_subscription_plan(
    plan_id: int,
    new_name: str,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Duplicate an existing subscription plan with a new name
    
    Useful for creating similar plans with minor modifications
    """
    
    original_plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.id == plan_id).first()
    if not original_plan:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    
    # Create duplicate with new name
    duplicate_plan = SubscriptionPlan(
        category_id=original_plan.category_id,
        name=new_name,
        description=original_plan.description,
        duration=original_plan.duration,
        duration_days=original_plan.duration_days,
        price=original_plan.price,
        original_price=original_plan.original_price,
        discount_percentage=original_plan.discount_percentage,
        features=original_plan.features,
        max_test_attempts=original_plan.max_test_attempts,
        chatbot_query_limit=original_plan.chatbot_query_limit,
        is_active=False,  # Start as inactive for review
        is_featured=False,  # Don't duplicate featured status
        created_by=current_admin.id
    )
    
    db.add(duplicate_plan)
    db.commit()
    db.refresh(duplicate_plan)
    
    return {
        "message": "Subscription plan duplicated successfully",
        "original_plan_id": plan_id,
        "new_plan_id": duplicate_plan.id,
        "new_plan_name": duplicate_plan.name
    }


# 👥 USER SUBSCRIPTION MANAGEMENT
# ================================

# Schemas for User Subscription Management

class UserSubscriptionResponse(BaseModel):
    id: int
    user_id: int
    user_name: str
    user_email: str
    category_id: int
    category_name: str
    plan_id: Optional[int]
    plan_name: Optional[str]
    status: str
    started_at: datetime
    expires_at: datetime
    test_attempts_used: int
    chatbot_queries_used: int
    auto_renew: bool
    created_at: datetime
    updated_at: datetime
    
    # Additional computed fields
    days_remaining: int
    is_expired: bool
    usage_percentage: Optional[float]

class UserSubscriptionUpdate(BaseModel):
    status: Optional[str] = None
    expires_at: Optional[datetime] = None
    auto_renew: Optional[bool] = None
    test_attempts_used: Optional[int] = None
    chatbot_queries_used: Optional[int] = None

class UserSubscriptionCreate(BaseModel):
    user_id: int
    category_id: int
    plan_id: int
    expires_at: datetime
    auto_renew: bool = False


@router.get("/user-subscriptions", response_model=List[UserSubscriptionResponse])
async def get_all_user_subscriptions(
    user_id: Optional[int] = None,
    category_id: Optional[int] = None,
    status: Optional[str] = None,
    is_expired: Optional[bool] = None,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Get all user subscriptions with detailed information
    
    Query Parameters:
    - user_id: Filter by specific user
    - category_id: Filter by specific category
    - status: Filter by subscription status (active, expired, cancelled)
    - is_expired: Filter by expiration status
    """
    from sqlalchemy import text
    from datetime import datetime as dt
    
    # Use raw SQL to get comprehensive subscription data
    base_query = """
    SELECT 
        us.id, us.user_id, us.category_id, us.plan_id, us.status,
        us.started_at, us.expires_at, us.test_attempts_used, 
        us.chatbot_queries_used, us.auto_renew, us.created_at, us.updated_at,
        u.full_name as user_name, u.email as user_email,
        c.name as category_name,
        sp.name as plan_name, sp.max_test_attempts, sp.chatbot_query_limit
    FROM user_subscriptions us
    LEFT JOIN users u ON us.user_id = u.id
    LEFT JOIN categories c ON us.category_id = c.id
    LEFT JOIN subscription_plans sp ON us.plan_id = sp.id
    WHERE 1=1
    """
    
    params = {}
    if user_id:
        base_query += " AND us.user_id = :user_id"
        params["user_id"] = user_id
    
    if category_id:
        base_query += " AND us.category_id = :category_id"
        params["category_id"] = category_id
    
    if status:
        base_query += " AND us.status = :status"
        params["status"] = status
    
    base_query += " ORDER BY us.created_at DESC"
    
    result = db.execute(text(base_query), params).fetchall()
    
    response_subscriptions = []
    current_time = dt.utcnow()
    
    for row in result:
        # Calculate days remaining
        expires_at = row[6]  # expires_at
        if isinstance(expires_at, str):
            expires_at = dt.fromisoformat(expires_at.replace('Z', '+00:00'))
        
        days_remaining = (expires_at - current_time).days if expires_at > current_time else 0
        is_expired = expires_at <= current_time
        
        # Filter by expiration status if requested
        if is_expired is not None and bool(is_expired) != is_expired:
            continue
        
        # Calculate usage percentage
        usage_percentage = None
        max_attempts = row[16]  # max_test_attempts
        attempts_used = row[7]   # test_attempts_used
        
        if max_attempts and max_attempts > 0:
            usage_percentage = (attempts_used / max_attempts) * 100
        
        response_subscriptions.append(UserSubscriptionResponse(
            id=row[0],
            user_id=row[1],
            user_name=row[12] or "Unknown User",
            user_email=row[13] or "No Email",
            category_id=row[2],
            category_name=row[14] or "Unknown Category",
            plan_id=row[3],
            plan_name=row[15] or "No Plan",
            status=row[4],
            started_at=row[5],
            expires_at=row[6],
            test_attempts_used=row[7],
            chatbot_queries_used=row[8],
            auto_renew=bool(row[9]),
            created_at=row[10],
            updated_at=row[11],
            days_remaining=days_remaining,
            is_expired=is_expired,
            usage_percentage=usage_percentage
        ))
    
    return response_subscriptions


@router.get("/user-subscriptions/{subscription_id}", response_model=UserSubscriptionResponse)
async def get_user_subscription(
    subscription_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """Get detailed information about a specific user subscription"""
    from sqlalchemy import text
    from datetime import datetime as dt
    
    query = """
    SELECT 
        us.id, us.user_id, us.category_id, us.plan_id, us.status,
        us.started_at, us.expires_at, us.test_attempts_used, 
        us.chatbot_queries_used, us.auto_renew, us.created_at, us.updated_at,
        u.full_name as user_name, u.email as user_email,
        c.name as category_name,
        sp.name as plan_name, sp.max_test_attempts, sp.chatbot_query_limit
    FROM user_subscriptions us
    LEFT JOIN users u ON us.user_id = u.id
    LEFT JOIN categories c ON us.category_id = c.id
    LEFT JOIN subscription_plans sp ON us.plan_id = sp.id
    WHERE us.id = :subscription_id
    """
    
    result = db.execute(text(query), {"subscription_id": subscription_id}).fetchone()
    
    if not result:
        raise HTTPException(status_code=404, detail="User subscription not found")
    
    # Calculate days remaining and usage
    current_time = dt.utcnow()
    expires_at = result[6]
    if isinstance(expires_at, str):
        expires_at = dt.fromisoformat(expires_at.replace('Z', '+00:00'))
    
    days_remaining = (expires_at - current_time).days if expires_at > current_time else 0
    is_expired = expires_at <= current_time
    
    usage_percentage = None
    max_attempts = result[16]
    attempts_used = result[7]
    
    if max_attempts and max_attempts > 0:
        usage_percentage = (attempts_used / max_attempts) * 100
    
    return UserSubscriptionResponse(
        id=result[0],
        user_id=result[1],
        user_name=result[12] or "Unknown User",
        user_email=result[13] or "No Email",
        category_id=result[2],
        category_name=result[14] or "Unknown Category",
        plan_id=result[3],
        plan_name=result[15] or "No Plan",
        status=result[4],
        started_at=result[5],
        expires_at=result[6],
        test_attempts_used=result[7],
        chatbot_queries_used=result[8],
        auto_renew=bool(result[9]),
        created_at=result[10],
        updated_at=result[11],
        days_remaining=days_remaining,
        is_expired=is_expired,
        usage_percentage=usage_percentage
    )


@router.put("/user-subscriptions/{subscription_id}", response_model=UserSubscriptionResponse)
async def update_user_subscription(
    subscription_id: int,
    subscription_data: UserSubscriptionUpdate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Update a user subscription
    
    Allows admins to:
    - Change subscription status (active, expired, cancelled)
    - Extend expiration date
    - Toggle auto-renewal
    - Reset usage counters
    """
    from app.models.subscription import UserSubscription, SubscriptionStatus
    
    subscription = db.query(UserSubscription).filter(UserSubscription.id == subscription_id).first()
    if not subscription:
        raise HTTPException(status_code=404, detail="User subscription not found")
    
    # Update fields if provided
    if subscription_data.status:
        # Validate status
        valid_statuses = [status.value for status in SubscriptionStatus]
        if subscription_data.status not in valid_statuses:
            raise HTTPException(
                status_code=400, 
                detail=f"Invalid status. Must be one of: {', '.join(valid_statuses)}")
        subscription.status = SubscriptionStatus(subscription_data.status)
    
    if subscription_data.expires_at:
        subscription.expires_at = subscription_data.expires_at
    
    if subscription_data.auto_renew is not None:
        subscription.auto_renew = subscription_data.auto_renew
    
    if subscription_data.test_attempts_used is not None:
        subscription.test_attempts_used = subscription_data.test_attempts_used
    
    if subscription_data.chatbot_queries_used is not None:
        subscription.chatbot_queries_used = subscription_data.chatbot_queries_used
    
    db.commit()
    db.refresh(subscription)
    
    # Return updated subscription using the get endpoint
    return await get_user_subscription(subscription_id, current_admin, db)


@router.post("/user-subscriptions", status_code=201, response_model=UserSubscriptionResponse)
async def create_user_subscription(
    subscription_data: UserSubscriptionCreate,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Create a new user subscription (Admin grant)
    
    Allows admins to manually grant subscriptions to users
    """
    from app.models.subscription import UserSubscription, SubscriptionStatus
    from app.models.user import User
    from app.models.category import Category
    from app.models.subscription import SubscriptionPlan
    
    # Validate user exists
    user = db.query(User).filter(User.id == subscription_data.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Validate category exists
    category = db.query(Category).filter(Category.id == subscription_data.category_id).first()
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    # Validate plan exists (using raw SQL to avoid enum issues)
    from sqlalchemy import text
    plan_check = db.execute(text("SELECT id, name FROM subscription_plans WHERE id = :plan_id"), 
                           {"plan_id": subscription_data.plan_id}).fetchone()
    if not plan_check:
        raise HTTPException(status_code=404, detail="Subscription plan not found")
    
    # Check if user already has active subscription for this category
    existing = db.query(UserSubscription).filter(
        UserSubscription.user_id == subscription_data.user_id,
        UserSubscription.category_id == subscription_data.category_id,
        UserSubscription.status == SubscriptionStatus.ACTIVE
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=400, 
            detail=f"User already has an active subscription for {category.name}")
    
    # Create new subscription
    from datetime import datetime as dt
    new_subscription = UserSubscription(
        user_id=subscription_data.user_id,
        category_id=subscription_data.category_id,
        plan_id=subscription_data.plan_id,
        status=SubscriptionStatus.ACTIVE,
        started_at=dt.utcnow(),
        expires_at=subscription_data.expires_at,
        auto_renew=subscription_data.auto_renew,
        test_attempts_used=0,
        chatbot_queries_used=0
    )
    
    db.add(new_subscription)
    db.commit()
    db.refresh(new_subscription)
    
    # Return the created subscription
    return await get_user_subscription(new_subscription.id, current_admin, db)


@router.delete("/user-subscriptions/{subscription_id}")
async def cancel_user_subscription(
    subscription_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Cancel/Delete a user subscription
    
    Sets status to CANCELLED rather than deleting the record for audit purposes
    """
    from app.models.subscription import UserSubscription, SubscriptionStatus
    
    subscription = db.query(UserSubscription).filter(UserSubscription.id == subscription_id).first()
    if not subscription:
        raise HTTPException(status_code=404, detail="User subscription not found")
    
    # Cancel subscription instead of deleting
    subscription.status = SubscriptionStatus.CANCELLED
    subscription.auto_renew = False
    
    db.commit()
    
    return {
        "message": "User subscription cancelled successfully",
        "subscription_id": subscription_id,
        "status": "cancelled"
    }


@router.post("/user-subscriptions/{subscription_id}/extend")
async def extend_user_subscription(
    subscription_id: int,
    days: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Extend a user subscription by specified number of days
    """
    from app.models.subscription import UserSubscription, SubscriptionStatus
    from datetime import timedelta
    
    if days <= 0:
        raise HTTPException(status_code=400, detail="Extension days must be positive")
    
    subscription = db.query(UserSubscription).filter(UserSubscription.id == subscription_id).first()
    if not subscription:
        raise HTTPException(status_code=404, detail="User subscription not found")
    
    # Extend expiration date
    subscription.expires_at = subscription.expires_at + timedelta(days=days)
    
    # If subscription was expired, reactivate it
    if subscription.status == SubscriptionStatus.EXPIRED:
        subscription.status = SubscriptionStatus.ACTIVE
    
    db.commit()
    
    return {
        "message": f"Subscription extended by {days} days",
        "subscription_id": subscription_id,
        "new_expires_at": subscription.expires_at.isoformat(),
        "status": subscription.status.value
    }


@router.post("/user-subscriptions/{subscription_id}/reset-usage")
async def reset_subscription_usage(
    subscription_id: int,
    current_admin: User = Depends(get_current_active_admin),
    db: Session = Depends(get_db)
):
    """
    Reset usage counters for a subscription (test attempts and chatbot queries)
    """
    from app.models.subscription import UserSubscription
    
    subscription = db.query(UserSubscription).filter(UserSubscription.id == subscription_id).first()
    if not subscription:
        raise HTTPException(status_code=404, detail="User subscription not found")
    
    # Reset usage counters
    old_test_attempts = subscription.test_attempts_used
    old_chatbot_queries = subscription.chatbot_queries_used
    
    subscription.test_attempts_used = 0
    subscription.chatbot_queries_used = 0
    
    db.commit()
    
    return {
        "message": "Usage counters reset successfully",
        "subscription_id": subscription_id,
        "reset_data": {
            "test_attempts_reset": old_test_attempts,
            "chatbot_queries_reset": old_chatbot_queries
        }
    }
