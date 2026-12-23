"""SSE 流式对话路由：POST /api/chat/stream。

职责：
1. 会话/消息落库、Trace 落库；
2. 根据配置选择真实 ReAct 引擎或 Demo Mock 引擎；
3. 以 SSE 推送事件，带 15s 心跳、断连检测与异常兜底。
"""
import asyncio
import json
import time
import uuid
from datetime import datetime
from typing import Any, AsyncIterator, Dict, List

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..agent.llm_client import LLMClient
from ..agent.mock_engine import run_mock_engine
from ..agent.react_engine import run_react_engine
from ..config import SSE_HEARTBEAT_S
from ..database import SessionLocal, get_db
from ..db.models import AgentTrace, MessageRecord, SessionRecord
from ..db.schemas import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])

_SENTINEL = object()


def format_sse(event: str, data: Dict[str, Any]) -> str:
    """将事件编码为 SSE 帧。"""
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n"


def _prepare_session(db: Session, payload: ChatRequest, use_mock: bool) -> tuple:
    """确保会话存在、写入用户消息，返回 (session, user_message_id, history)。"""
    session = None
    if payload.session_id:
        session = db.query(SessionRecord).filter(SessionRecord.id == payload.session_id).first()
    if session is None:
        session = SessionRecord(id=uuid.uuid4().hex, title=payload.message.strip()[:40] or "新对话")
        db.add(session)
        db.commit()
        db.refresh(session)
    else:
        if session.title == "新对话" and payload.message.strip():
            session.title = payload.message.strip()[:40]
            session.updated_at = datetime.utcnow()
        else:
            session.updated_at = datetime.utcnow()
        db.commit()

    history_rows = (
        db.query(MessageRecord)
        .filter(MessageRecord.session_id == session.id)
        .order_by(MessageRecord.created_at.asc())
        .all()
    )
    history: List[Dict[str, str]] = []
    for m in history_rows:
        # 真实模型模式下过滤掉 Demo Mock 生成的助手消息，避免模型模仿剧本化回答
        if not use_mock and m.role == "assistant" and m.trace_id:
            trace = db.query(AgentTrace).filter(AgentTrace.id == m.trace_id).first()
            if trace and trace.mode == "mock":
                continue
        history.append({"role": m.role, "content": m.content})

    user_msg = MessageRecord(
        id=uuid.uuid4().hex,
        session_id=session.id,
        role="user",
        content=payload.message,
    )
    db.add(user_msg)
    db.commit()
    return session, user_msg.id, history


@router.post("/stream")
async def chat_stream(payload: ChatRequest, request: Request, db: Session = Depends(get_db)):
    """流式对话接口：返回 text/event-stream。"""
    use_mock = payload.config.demo_mode or not (payload.config.api_key or "").strip()
    session, _, history = _prepare_session(db, payload, use_mock)
    session_id = session.id
    message_id = uuid.uuid4().hex
    trace_id = uuid.uuid4().hex

    mode = "mock" if use_mock else "live"
    model_name = "demo-mock" if use_mock else payload.config.model
    started_at = time.perf_counter()

    async def event_generator() -> AsyncIterator[str]:
        trace_db = SessionLocal()
        events_log: List[Dict[str, Any]] = []
        final_content: List[str] = []
        steps = 0
        tool_calls = 0
        prompt_tokens = 0
        completion_tokens = 0
        finish_reason = "stop"
        error_flag = False
        queue: "asyncio.Queue[Any]" = asyncio.Queue()

        try:
            yield format_sse("meta", {
                "session_id": session_id,
                "message_id": message_id,
                "trace_id": trace_id,
                "mode": mode,
                "model": model_name,
            })

            async def producer() -> None:
                try:
                    if use_mock:
                        async for ev in run_mock_engine(trace_db, history, payload.message):
                            await queue.put(ev)
                    else:
                        llm = LLMClient(payload.config)
                        async for ev in run_react_engine(trace_db, llm, history, payload.message):
                            await queue.put(ev)
                except Exception as exc:  # noqa: BLE001 引擎异常转 error 事件
                    await queue.put({
                        "event": "error",
                        "data": {
                            "code": "ENGINE_EXCEPTION",
                            "message": f"Agent 引擎异常：{type(exc).__name__}: {exc}",
                            "recoverable": True,
                        },
                    })
                finally:
                    await queue.put(_SENTINEL)

            producer_task = asyncio.create_task(producer())

            while True:
                if await request.is_disconnected():
                    producer_task.cancel()
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=SSE_HEARTBEAT_S)
                except asyncio.TimeoutError:
                    yield format_sse("heartbeat", {"ts": int(time.time())})
                    continue

                if item is _SENTINEL:
                    break

                event = item.get("event", "message")
                data = item.get("data", {})
                events_log.append({"event": event, "data": data})

                if event == "token":
                    final_content.append(str(data.get("delta", "")))
                elif event == "done":
                    steps = int(data.get("steps", 0))
                    tool_calls = int(data.get("tool_calls", 0))
                    tokens = data.get("tokens", {}) or {}
                    prompt_tokens = int(tokens.get("prompt", 0))
                    completion_tokens = int(tokens.get("completion", 0))
                    finish_reason = str(data.get("finish_reason", "stop"))
                    continue
                elif event == "error":
                    error_flag = True
                    finish_reason = "error"

                yield format_sse(event, data)

            if not producer_task.done():
                producer_task.cancel()
                try:
                    await producer_task
                except (asyncio.CancelledError, Exception):
                    pass

            elapsed_ms = int((time.perf_counter() - started_at) * 1000)

            if not error_flag:
                yield format_sse("done", {
                    "trace_id": trace_id,
                    "steps": steps,
                    "tool_calls": tool_calls,
                    "tokens": {
                        "prompt": prompt_tokens,
                        "completion": completion_tokens,
                        "total": prompt_tokens + completion_tokens,
                    },
                    "elapsed_ms": elapsed_ms,
                    "finish_reason": finish_reason,
                })

            # 落库：助手消息 + Trace
            content = "".join(final_content).strip()
            if content:
                trace_db.add(MessageRecord(
                    id=message_id,
                    session_id=session_id,
                    role="assistant",
                    content=content,
                    trace_id=trace_id,
                ))
            trace_db.add(AgentTrace(
                id=trace_id,
                session_id=session_id,
                message_id=message_id,
                mode=mode,
                model=model_name,
                steps=steps,
                tool_calls=tool_calls,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
                elapsed_ms=elapsed_ms,
                events_json=json.dumps(events_log, ensure_ascii=False, default=str),
            ))
            session_row = trace_db.query(SessionRecord).filter(SessionRecord.id == session_id).first()
            if session_row:
                session_row.updated_at = datetime.utcnow()
            trace_db.commit()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 兜底：任何未捕获异常都转 error 事件
            yield format_sse("error", {
                "code": "STREAM_ERROR",
                "message": f"流式响应异常：{type(exc).__name__}: {exc}",
                "recoverable": True,
            })
        finally:
            trace_db.close()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
