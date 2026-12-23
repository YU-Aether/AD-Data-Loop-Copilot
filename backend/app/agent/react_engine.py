"""手写 ReAct / Function Calling 循环引擎（基于原生 openai SDK，不依赖任何 Agent 框架）。

产出统一事件流：每个元素为 {"event": str, "data": dict}，由上层路由转换为 SSE。
"""
import asyncio
import json
import time
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ..config import MAX_STEPS
from .llm_client import LLMClient
from .prompts import build_messages
from .tools import TOOL_SCHEMAS, execute_tool, parse_arguments


def _estimate_tokens(text: str) -> int:
    """无 usage 返回时的粗略估算：中文约 1 字 1 token，英文约 4 字符 1 token。"""
    return max(1, len(text) // 2)


def _chunk_text(text: str, size: int = 24) -> List[str]:
    return [text[i:i + size] for i in range(0, len(text), size)]


async def run_react_engine(
    db: Session,
    llm: LLMClient,
    history: List[Dict[str, str]],
    user_message: str,
) -> AsyncIterator[Dict[str, Any]]:
    """执行最多 MAX_STEPS 轮 ReAct 循环，逐事件 yield。"""
    messages: List[Dict[str, Any]] = build_messages(history, user_message)
    tool_call_count = 0
    prompt_tokens = 0
    completion_tokens = 0
    steps_used = 0

    for step in range(1, MAX_STEPS + 1):
        steps_used = step
        content_buffer = ""
        tool_calls_acc: Dict[int, Dict[str, Any]] = {}
        finish_reason: Optional[str] = None

        try:
            stream = await llm.chat_stream(messages, TOOL_SCHEMAS)
            async for chunk in stream:
                if not chunk.choices:
                    # 部分兼容端点会在最后一个 chunk 携带 usage 且 choices 为空
                    usage = getattr(chunk, "usage", None)
                    if usage:
                        prompt_tokens = max(prompt_tokens, int(getattr(usage, "prompt_tokens", 0) or 0))
                        completion_tokens = max(completion_tokens, int(getattr(usage, "completion_tokens", 0) or 0))
                    continue
                choice = chunk.choices[0]
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
                delta = choice.delta
                if delta is None:
                    continue

                # 思考内容（DeepSeek-R1 等推理模型会返回 reasoning_content）
                reasoning = getattr(delta, "reasoning_content", None)
                if reasoning:
                    yield {"event": "thought", "data": {"step": step, "content": reasoning}}

                if delta.content:
                    content_buffer += delta.content

                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index if tc.index is not None else 0
                        slot = tool_calls_acc.setdefault(idx, {
                            "id": tc.id or f"call_{step}_{idx}",
                            "name": "",
                            "arguments": "",
                        })
                        if tc.id:
                            slot["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                slot["name"] += tc.function.name
                            if tc.function.arguments:
                                slot["arguments"] += tc.function.arguments
        except Exception as exc:  # noqa: BLE001 LLM 调用异常转为 error 事件
            yield {
                "event": "error",
                "data": {
                    "code": "LLM_CALL_FAILED",
                    "message": f"模型调用失败：{type(exc).__name__}: {exc}",
                    "recoverable": True,
                },
            }
            return

        if not prompt_tokens:
            prompt_tokens += _estimate_tokens(json.dumps(messages, ensure_ascii=False))
        if content_buffer:
            completion_tokens += _estimate_tokens(content_buffer)

        # ---------- 情况 A：无工具调用 → 最终回答 ----------
        if not tool_calls_acc:
            if content_buffer.strip():
                for piece in _chunk_text(content_buffer):
                    yield {"event": "token", "data": {"delta": piece}}
                    await asyncio.sleep(0.008)
            yield {
                "event": "done",
                "data": {
                    "steps": steps_used,
                    "tool_calls": tool_call_count,
                    "tokens": {
                        "prompt": prompt_tokens,
                        "completion": completion_tokens,
                        "total": prompt_tokens + completion_tokens,
                    },
                    "finish_reason": finish_reason or "stop",
                },
            }
            return

        # ---------- 情况 B：有工具调用 ----------
        if content_buffer.strip():
            yield {"event": "thought", "data": {"step": step, "content": content_buffer.strip()}}

        ordered = [tool_calls_acc[i] for i in sorted(tool_calls_acc.keys())]
        assistant_tool_calls = []
        for call in ordered:
            arguments = parse_arguments(call["arguments"])
            assistant_tool_calls.append({
                "id": call["id"],
                "type": "function",
                "function": {"name": call["name"], "arguments": call["arguments"] or "{}"},
            })
            yield {
                "event": "tool_call",
                "data": {
                    "step": step,
                    "call_id": call["id"],
                    "tool": call["name"],
                    "arguments": arguments,
                    "summary": _summarize_tool_call(call["name"], arguments),
                },
            }

        messages.append({"role": "assistant", "content": content_buffer or None, "tool_calls": assistant_tool_calls})

        for call in ordered:
            arguments = parse_arguments(call["arguments"])
            observation, latency_ms = execute_tool(db, call["name"], arguments)
            tool_call_count += 1
            ok = not (isinstance(observation, dict) and "error" in observation)

            yield {
                "event": "tool_result",
                "data": {
                    "step": step,
                    "call_id": call["id"],
                    "tool": call["name"],
                    "ok": ok,
                    "latency_ms": latency_ms,
                    "observation": observation,
                    "error": observation.get("error") if not ok else None,
                },
            }

            # 领域专属事件
            if call["name"] == "adas_spec_rag" and ok:
                yield {
                    "event": "rag_hit",
                    "data": {
                        "step": step,
                        "call_id": call["id"],
                        "query": observation.get("query", ""),
                        "hits": observation.get("hits", []),
                    },
                }
            elif call["name"] == "render_kinematics_chart" and ok:
                yield {
                    "event": "chart",
                    "data": {
                        "step": step,
                        "call_id": call["id"],
                        "trip_id": observation.get("trip_id"),
                        "title": observation.get("title"),
                        "scenario_tag": observation.get("scenario_tag"),
                        "takeover_level": observation.get("takeover_level"),
                        "event_time_s": observation.get("event_time_s", 0.0),
                        "annotations": observation.get("annotations", []),
                        "summary": observation.get("summary", {}),
                        "series": observation.get("series", {}),
                    },
                }
            elif call["name"] == "create_sim_issue" and ok:
                yield {"event": "sim_issue_created", "data": {"issue": observation}}

            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": json.dumps(observation, ensure_ascii=False, default=str),
            })

    # 超过最大步数仍未收敛
    yield {
        "event": "error",
        "data": {
            "code": "MAX_STEPS_EXCEEDED",
            "message": f"已达到最大推理步数 {MAX_STEPS}，请缩小问题范围或开启新的对话重试。",
            "recoverable": True,
        },
    }


def _summarize_tool_call(name: str, arguments: Dict[str, Any]) -> str:
    """生成人类可读的工具调用摘要，供前端时间线展示。"""
    if name == "adas_spec_rag":
        return f"检索规范：{arguments.get('query', '')}"
    if name == "roadtest_telemetry_sql":
        qt = arguments.get("query_type", "")
        target = arguments.get("trip_id") or arguments.get("weather") or arguments.get("trigger_reason") or ""
        return f"查询路测日志（{qt}{(' · ' + str(target)) if target else ''}）"
    if name == "render_kinematics_chart":
        return f"绘制 {arguments.get('trip_id', '')} 运动学曲线"
    if name == "create_sim_issue":
        return f"创建仿真工单（{arguments.get('module', '')} / {arguments.get('priority', '')}）"
    return name
