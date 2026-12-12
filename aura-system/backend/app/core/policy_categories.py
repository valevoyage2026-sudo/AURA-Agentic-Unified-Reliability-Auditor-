"""Org-scoped policy categories. A document's category is stored as metadata["category_id"]."""

import uuid
from typing import Dict, List, Optional

from fastapi import HTTPException

from app.db import session as db_session
from app.db.models import PolicyCategoryDB

MAX_NAME = 80


def _db():
    if db_session.SessionLocal is None:
        raise HTTPException(status_code=503, detail="Category storage is unavailable.")
    return db_session.SessionLocal()


def _clean(name: str) -> str:
    name = " ".join((name or "").split())
    if not name or len(name) > MAX_NAME:
        raise HTTPException(status_code=422, detail=f"Category name must be 1-{MAX_NAME} characters.")
    return name


def _taken(db, org_id: str, name: str, ignore_id: Optional[str] = None) -> bool:
    rows = db.query(PolicyCategoryDB).filter(PolicyCategoryDB.org_id == org_id).all()
    return any(r.name.lower() == name.lower() and r.id != ignore_id for r in rows)


def _out(row: PolicyCategoryDB, counts: Dict[str, int]) -> Dict:
    return {"id": row.id, "name": row.name, "document_count": counts.get(row.id, 0)}


def list_categories(org_id: str, counts: Dict[str, int]) -> List[Dict]:
    db = _db()
    try:
        rows = db.query(PolicyCategoryDB).filter(PolicyCategoryDB.org_id == org_id).all()
        return sorted((_out(r, counts) for r in rows), key=lambda c: c["name"].lower())
    finally:
        db.close()


def exists(org_id: str, category_id: str) -> bool:
    db = _db()
    try:
        return db.query(PolicyCategoryDB).filter_by(id=category_id, org_id=org_id).first() is not None
    finally:
        db.close()


def create(org_id: str, name: str) -> Dict:
    name = _clean(name)
    db = _db()
    try:
        if _taken(db, org_id, name):
            raise HTTPException(status_code=409, detail="A category with this name already exists.")
        row = PolicyCategoryDB(id=f"cat_{uuid.uuid4().hex[:12]}", org_id=org_id, name=name)
        db.add(row)
        db.commit()
        return _out(row, {})
    finally:
        db.close()


def rename(org_id: str, category_id: str, name: str, counts: Dict[str, int]) -> Dict:
    name = _clean(name)
    db = _db()
    try:
        row = db.query(PolicyCategoryDB).filter_by(id=category_id, org_id=org_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Category not found.")
        if _taken(db, org_id, name, ignore_id=category_id):
            raise HTTPException(status_code=409, detail="A category with this name already exists.")
        row.name = name
        db.commit()
        return _out(row, counts)
    finally:
        db.close()


def delete(org_id: str, category_id: str, document_count: int) -> None:
    if document_count:
        raise HTTPException(status_code=409, detail="Move or delete the documents in this category first.")
    db = _db()
    try:
        row = db.query(PolicyCategoryDB).filter_by(id=category_id, org_id=org_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Category not found.")
        db.delete(row)
        db.commit()
    finally:
        db.close()
