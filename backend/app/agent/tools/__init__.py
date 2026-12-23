"""工具注册表：OpenAI Function Calling Schema + 统一分发。"""
import json
import time
from typing import Any, Dict, List, Tuple

from sqlalchemy.orm import Session

from .adas_spec_rag import adas_spec_rag
from .create_sim_issue import create_sim_issue
from .render_kinematics_chart import render_kinematics_chart
from .roadtest_telemetry_sql import roadtest_telemetry_sql

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "adas_spec_rag",
            "description": "从智驾规范文档（《城市NOA功能ODD规范》《接管定级与功能安全标准》及用户上传文档）中做 RAG 语义检索，返回引用条款原文与来源文档。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索问题，例如：暴雨夜间是否超出 ODD"},
                    "top_k": {"type": "integer", "description": "返回条数，默认 3", "default": 3},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "roadtest_telemetry_sql",
            "description": "安全查询路测接管日志表与 CAN 信号摘要，支持场景 TopN 聚合、按 trip_id 查详情、按天气/光照/接管等级/触发原因筛选、TTC 统计。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query_type": {
                        "type": "string",
                        "enum": ["scenario_topn", "takeover_detail", "filter_takeovers", "ttc_stats", "level_distribution"],
                        "description": "查询类型",
                    },
                    "trip_id": {"type": "string", "description": "Trip ID，如 NHTSA-ADS-30270-16196-v1"},
                    "weather": {"type": "string", "description": "天气筛选：晴/阴/雨/暴雨"},
                    "lighting": {"type": "string", "description": "光照筛选：白天/黄昏/夜间"},
                    "level": {"type": "string", "description": "接管等级：P0/P1/P2/P3"},
                    "trigger_reason": {"type": "string", "description": "触发原因关键词"},
                    "limit": {"type": "integer", "description": "返回条数，默认 5"},
                },
                "required": ["query_type"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_kinematics_chart",
            "description": "提取某次接管前后 10 秒的运动学时序数据（自车车速 km/h、目标物相对距离 m、TTC 碰撞时间 s），生成前端内嵌双轴折线图。",
            "parameters": {
                "type": "object",
                "properties": {
                    "trip_id": {"type": "string", "description": "Trip ID，如 NHTSA-ADS-30270-16196-v1"},
                },
                "required": ["trip_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_sim_issue",
            "description": "创建一条结构化数据闭环工单，支持 4 种处置类型：sim_regression 仿真回归（自动下发仿真回放任务）、data_collection 数据补采、spec_revision 规范修订、model_training 模型训练。缺省参数会自动推导。",
            "parameters": {
                "type": "object",
                "properties": {
                    "trip_id": {"type": "string", "description": "关联路测 Trip ID；可省略，省略时自动选取风险最高、最近的一条真实接管记录"},
                    "issue_type": {
                        "type": "string",
                        "enum": ["sim_regression", "data_collection", "spec_revision", "model_training"],
                        "description": "处置类型：sim_regression 仿真回归（默认，自动触发仿真）、data_collection 数据补采、spec_revision 规范修订、model_training 模型训练",
                    },
                    "assignee": {"type": "string", "description": "指派对象（团队/角色）；可省略，按处置类型与模块自动推导"},
                    "scenario_tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "场景标签，如 [\"VRU 碰撞（Pedestrian）\", \"夜间\"]；可省略，自动取记录的场景标签",
                    },
                    "module": {"type": "string", "enum": ["Perception", "Planning", "Control"], "description": "指派模块；可省略，按触发原因自动推导"},
                    "priority": {"type": "string", "enum": ["P0", "P1", "P2", "P3"], "description": "优先级；可省略，取记录的接管等级"},
                    "title": {"type": "string", "description": "工单标题（可省略，自动生成）"},
                    "description": {"type": "string", "description": "工单描述（可省略，自动生成）"},
                },
                "required": [],
            },
        },
    },
]

TOOL_NAMES = [t["function"]["name"] for t in TOOL_SCHEMAS]


def parse_arguments(raw: Any) -> Dict[str, Any]:
    """兼容 dict / JSON 字符串两种参数形态。"""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}
    return {}


def execute_tool(db: Session, name: str, arguments: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
    """执行工具，返回 (observation, latency_ms)。异常转为 error observation 供 LLM 自我修正。"""
    start = time.perf_counter()
    try:
        if name == "adas_spec_rag":
            result = adas_spec_rag(db, query=str(arguments.get("query", "")), top_k=int(arguments.get("top_k", 3) or 3))
        elif name == "roadtest_telemetry_sql":
            result = roadtest_telemetry_sql(
                db,
                query_type=str(arguments.get("query_type", "scenario_topn")),
                trip_id=arguments.get("trip_id"),
                weather=arguments.get("weather"),
                lighting=arguments.get("lighting"),
                level=arguments.get("level"),
                trigger_reason=arguments.get("trigger_reason"),
                limit=int(arguments.get("limit", 5) or 5),
            )
        elif name == "render_kinematics_chart":
            result = render_kinematics_chart(db, trip_id=str(arguments.get("trip_id", "")))
        elif name == "create_sim_issue":
            result = create_sim_issue(
                db,
                trip_id=str(arguments.get("trip_id", "") or ""),
                issue_type=str(arguments.get("issue_type", "") or "sim_regression"),
                assignee=str(arguments.get("assignee", "") or ""),
                scenario_tags=arguments.get("scenario_tags", []),
                module=str(arguments.get("module", "") or ""),
                priority=str(arguments.get("priority", "") or ""),
                title=str(arguments.get("title", "") or ""),
                description=str(arguments.get("description", "") or ""),
            )
        else:
            result = {"error": f"未知工具: {name}，可用工具: {TOOL_NAMES}"}
    except Exception as exc:  # noqa: BLE001 工具异常必须回喂给 LLM
        result = {"error": f"工具执行异常: {type(exc).__name__}: {exc}"}
    latency_ms = int((time.perf_counter() - start) * 1000)
    return result, latency_ms
