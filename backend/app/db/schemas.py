"""Pydantic 请求/响应模型。"""
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class LLMConfig(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    demo_mode: bool = True


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str = Field(min_length=1)
    config: LLMConfig = Field(default_factory=LLMConfig)


class SessionOut(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class MessageOut(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    trace_id: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class SessionDetail(SessionOut):
    messages: List[MessageOut] = []


class TakeoverOut(BaseModel):
    id: int
    trip_id: str
    occurred_at: datetime
    city: str
    weather: str
    lighting: str
    road_type: str
    takeover_level: str
    trigger_reason: str
    scenario_tag: str
    ego_speed_kmh: float
    min_ttc_s: float
    duration_s: float
    description: str
    can_summary: Dict[str, Any] = {}

    class Config:
        from_attributes = True


class SimIssueCreate(BaseModel):
    trip_id: str
    issue_type: str = "sim_regression"
    assignee: str = ""
    scenario_tags: List[str] = []
    module: str = "Planning"
    priority: str = "P1"
    title: str = ""
    description: str = ""


class SimFixRegister(BaseModel):
    fix_plan: str = Field(min_length=1)
    fix_owner: str = ""
    fix_commit: str = ""
    fix_items: List[str] = []


class SimIssueOut(BaseModel):
    id: int
    trip_id: str
    issue_type: str = "sim_regression"
    assignee: str = ""
    scenario_tags: List[str]
    module: str
    priority: str
    title: str
    description: str
    status: str
    sim_status: str = "idle"
    sim_provider: str = ""
    sim_task_id: str = ""
    sim_result: Dict[str, Any] = {}
    sim_log: str = ""
    sim_dispatched_at: Optional[datetime] = None
    sim_finished_at: Optional[datetime] = None
    fix_plan: str = ""
    fix_owner: str = ""
    fix_commit: str = ""
    fix_items: List[str] = []
    fix_registered_at: Optional[datetime] = None
    baseline_result: Dict[str, Any] = {}
    retest_count: int = 0
    retest_history: List[Dict[str, Any]] = []
    created_at: datetime

    class Config:
        from_attributes = True


class DocumentOut(BaseModel):
    id: int
    title: str
    filename: str
    source_type: str
    chunk_count: int
    created_at: datetime

    class Config:
        from_attributes = True


class KnowledgeSearchRequest(BaseModel):
    query: str
    top_k: int = 3


class TraceOut(BaseModel):
    id: str
    session_id: Optional[str]
    message_id: Optional[str]
    mode: str
    model: str
    steps: int
    tool_calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    elapsed_ms: int
    events: List[Dict[str, Any]] = []
    created_at: datetime

    class Config:
        from_attributes = True
