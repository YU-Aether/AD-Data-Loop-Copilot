"""会话与消息路由。"""
import uuid
from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..db.models import AgentTrace, MessageRecord, SessionRecord
from ..db.schemas import MessageOut, SessionDetail, SessionOut

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.get("", response_model=List[SessionOut])
def list_sessions(db: Session = Depends(get_db)):
    return db.query(SessionRecord).order_by(SessionRecord.updated_at.desc()).all()


@router.post("", response_model=SessionOut)
def create_session(db: Session = Depends(get_db)):
    session = SessionRecord(id=uuid.uuid4().hex, title="新对话")
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("/{session_id}", response_model=SessionDetail)
def get_session(session_id: str, db: Session = Depends(get_db)):
    session = db.query(SessionRecord).filter(SessionRecord.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    messages = (
        db.query(MessageRecord)
        .filter(MessageRecord.session_id == session_id)
        .order_by(MessageRecord.created_at.asc())
        .all()
    )
    return SessionDetail(
        id=session.id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.delete("/{session_id}")
def delete_session(session_id: str, db: Session = Depends(get_db)):
    session = db.query(SessionRecord).filter(SessionRecord.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    db.query(MessageRecord).filter(MessageRecord.session_id == session_id).delete()
    db.query(AgentTrace).filter(AgentTrace.session_id == session_id).delete()
    db.delete(session)
    db.commit()
    return {"ok": True, "deleted": session_id}


@router.patch("/{session_id}")
def rename_session(session_id: str, title: str, db: Session = Depends(get_db)):
    session = db.query(SessionRecord).filter(SessionRecord.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    session.title = title[:120] or session.title
    session.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(session)
    return {"ok": True, "id": session.id, "title": session.title}
