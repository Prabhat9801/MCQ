"""
Public endpoints for browsing subjects
Students can browse subjects without authentication
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional
from app.core.database import get_db
from app.models.category import Subject
from app.models.test import TestSeries

router = APIRouter()


@router.get("/")
async def get_subjects(
    category_id: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """
    Get all active subjects
    
    Query Parameters:
    - category_id: Filter by category (optional)
    """
    query = db.query(Subject).filter(Subject.is_active == True)
    
    if category_id:
        query = query.filter(Subject.category_id == category_id)
    
    subjects = query.all()
    
    result = []
    for subject in subjects:
        # Count test series under this subject
        test_series_count = db.query(TestSeries).filter(
            TestSeries.subject_id == subject.id,
            TestSeries.is_active == True
        ).count()
        
        result.append({
            "id": subject.id,
            "category_id": subject.category_id,
            "name": subject.name,
            "slug": subject.slug,
            "description": subject.description,
            "is_active": subject.is_active,
            "test_series_count": test_series_count,
            "created_at": subject.created_at.isoformat() if subject.created_at else None
        })
    
    return result


@router.get("/{subject_id}")
async def get_subject(subject_id: int, db: Session = Depends(get_db)):
    """Get a specific subject by ID"""
    subject = db.query(Subject).filter(
        Subject.id == subject_id,
        Subject.is_active == True
    ).first()
    
    if not subject:
        raise HTTPException(status_code=404, detail="Subject not found")
    
    # Count test series
    test_series_count = db.query(TestSeries).filter(
        TestSeries.subject_id == subject.id,
        TestSeries.is_active == True
    ).count()
    
    return {
        "id": subject.id,
        "category_id": subject.category_id,
        "name": subject.name,
        "slug": subject.slug,
        "description": subject.description,
        "is_active": subject.is_active,
        "test_series_count": test_series_count,
        "created_at": subject.created_at.isoformat() if subject.created_at else None
    }
