"""Agent Trace 查询路由。"""
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..db.models import AgentTrace
from ..db.schemas import TraceOut

router = APIRouter(prefix="/api/traces", tags=["traces"])


def _trace_to_out(row: AgentTrace) -> TraceOut:
    try:
        events = json.loads(row.events_json or "[]")
        if not isinstance(events, list):
            events = []
    except (ValueError, TypeError):
        events = []
    return TraceOut(
        id=row.id,
        session_id=row.session_id,
        message_id=row.message_id,
        mode=row.mode,
        model=row.model,
        steps=row.steps,
        tool_calls=row.tool_calls,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
        total_tokens=row.total_tokens,
        elapsed_ms=row.elapsed_ms,
        events=events,
        created_at=row.created_at,
    )


@router.get("", response_model=List[TraceOut])
def list_traces(
    session_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(AgentTrace)
    if session_id:
        q = q.filter(AgentTrace.session_id == session_id)
    rows = q.order_by(AgentTrace.created_at.desc()).limit(limit).all()
    return [_trace_to_out(r) for r in rows]


@router.get("/{trace_id}", response_model=TraceOut)
def get_trace(trace_id: str, db: Session = Depends(get_db)):
    row = db.query(AgentTrace).filter(AgentTrace.id == trace_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Trace 不存在")
    return _trace_to_out(row)
