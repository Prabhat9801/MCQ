"""
Public endpoints for browsing test series
Students can browse test series without authentication
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional
from app.core.database import get_db
from app.models.test import TestSeries, Test, TestStatus

router = APIRouter()


@router.get("/")
async def get_test_series(
    subject_id: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """
    Get all active test series
    
    Query Parameters:
    - subject_id: Filter by subject (optional)
    """
    query = db.query(TestSeries).filter(TestSeries.is_active == True)
    
    if subject_id:
        query = query.filter(TestSeries.subject_id == subject_id)
    
    test_series_list = query.all()
    
    result = []
    for series in test_series_list:
        # Count active tests in this series
        tests_count = db.query(Test).filter(
            Test.test_series_id == series.id,
            Test.status == TestStatus.ACTIVE
        ).count()
        
        result.append({
            "id": series.id,
            "subject_id": series.subject_id,
            "name": series.name,
            "slug": series.slug,
            "description": series.description,
            "is_free": series.is_free,
            "is_active": series.is_active,
            "tests_count": tests_count,
            "created_at": series.created_at.isoformat() if series.created_at else None
        })
    
    return result


@router.get("/{series_id}")
async def get_test_series_detail(series_id: int, db: Session = Depends(get_db)):
    """Get a specific test series by ID"""
    series = db.query(TestSeries).filter(
        TestSeries.id == series_id,
        TestSeries.is_active == True
    ).first()
    
    if not series:
        raise HTTPException(status_code=404, detail="Test series not found")
    
    # Count tests
    tests_count = db.query(Test).filter(
        Test.test_series_id == series.id,
        Test.status == TestStatus.ACTIVE
    ).count()
    
    return {
        "id": series.id,
        "subject_id": series.subject_id,
        "name": series.name,
        "slug": series.slug,
        "description": series.description,
        "is_free": series.is_free,
        "is_active": series.is_active,
        "tests_count": tests_count,
        "created_at": series.created_at.isoformat() if series.created_at else None
    }
