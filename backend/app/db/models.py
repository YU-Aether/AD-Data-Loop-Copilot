"""SQLAlchemy ORM 模型定义。"""
from datetime import datetime

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from ..database import Base


class SessionRecord(Base):
    __tablename__ = "sessions"

    id = Column(String(64), primary_key=True)
    title = Column(String(255), nullable=False, default="新对话")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    messages = relationship("MessageRecord", back_populates="session", cascade="all, delete-orphan")


class MessageRecord(Base):
    __tablename__ = "messages"

    id = Column(String(64), primary_key=True)
    session_id = Column(String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True, nullable=False)
    role = Column(String(16), nullable=False)  # user / assistant
    content = Column(Text, nullable=False, default="")
    trace_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    session = relationship("SessionRecord", back_populates="messages")


class AgentTrace(Base):
    __tablename__ = "agent_traces"

    id = Column(String(64), primary_key=True)
    session_id = Column(String(64), index=True, nullable=True)
    message_id = Column(String(64), nullable=True)
    mode = Column(String(16), nullable=False, default="mock")  # live / mock
    model = Column(String(128), nullable=False, default="demo-mock")
    steps = Column(Integer, default=0)
    tool_calls = Column(Integer, default=0)
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    elapsed_ms = Column(Integer, default=0)
    events_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, default=datetime.utcnow)


class RoadtestTakeover(Base):
    __tablename__ = "roadtest_takeovers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trip_id = Column(String(64), unique=True, index=True, nullable=False)
    occurred_at = Column(DateTime, nullable=False)
    city = Column(String(64), nullable=False)
    weather = Column(String(32), nullable=False)
    lighting = Column(String(32), nullable=False)
    road_type = Column(String(64), nullable=False)
    takeover_level = Column(String(8), index=True, nullable=False)  # P0-P3
    trigger_reason = Column(String(128), nullable=False)
    scenario_tag = Column(String(128), nullable=False)
    ego_speed_kmh = Column(Float, nullable=False)
    min_ttc_s = Column(Float, nullable=False)
    duration_s = Column(Float, nullable=False)
    description = Column(Text, nullable=False, default="")
    can_summary_json = Column(Text, nullable=False, default="{}")


class CanKinematics(Base):
    __tablename__ = "can_kinematics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trip_id = Column(String(64), ForeignKey("roadtest_takeovers.trip_id"), index=True, nullable=False)
    t_offset_s = Column(Float, nullable=False)
    speed_kmh = Column(Float, nullable=False)
    rel_dist_m = Column(Float, nullable=False)
    ttc_s = Column(Float, nullable=True)
    brake_pressure = Column(Float, nullable=True)
    steering_angle = Column(Float, nullable=True)


class SimIssue(Base):
    __tablename__ = "sim_issues"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trip_id = Column(String(64), index=True, nullable=False)
    # 工单处置类型：sim_regression 仿真回归 / data_collection 数据补采 / spec_revision 规范修订 / model_training 模型训练
    issue_type = Column(String(32), index=True, nullable=False, default="sim_regression")
    assignee = Column(String(64), nullable=False, default="")  # 指派对象（团队/角色）
    scenario_tags = Column(Text, nullable=False, default="[]")  # JSON 数组
    module = Column(String(32), nullable=False)  # Perception / Planning / Control
    priority = Column(String(8), nullable=False)  # P0-P3
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False, default="")
    status = Column(String(32), nullable=False, default="open")
    # 仿真任务状态：idle 未下发 / queued 已入队 / running 仿真中 / passed 通过 / failed 未通过 / error 异常
    sim_status = Column(String(32), nullable=False, default="idle")
    sim_provider = Column(String(32), nullable=False, default="")  # local / remote
    sim_task_id = Column(String(128), nullable=False, default="")
    sim_result_json = Column(Text, nullable=False, default="{}")
    sim_log = Column(Text, nullable=False, default="")
    sim_dispatched_at = Column(DateTime, nullable=True)
    sim_finished_at = Column(DateTime, nullable=True)
    # 修复闭环：修复登记 + 复测对比
    fix_plan = Column(Text, nullable=False, default="")
    fix_owner = Column(String(64), nullable=False, default="")
    fix_commit = Column(String(64), nullable=False, default="")
    fix_items_json = Column(Text, nullable=False, default="[]")
    fix_registered_at = Column(DateTime, nullable=True)
    baseline_result_json = Column(Text, nullable=False, default="{}")
    retest_count = Column(Integer, nullable=False, default=0)
    retest_history_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime, default=datetime.utcnow)


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(255), nullable=False)
    filename = Column(String(255), nullable=False, default="")
    source_type = Column(String(16), nullable=False, default="upload")  # upload / remote
    content = Column(Text, nullable=False, default="")
    chunk_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    chunk_index = Column(Integer, nullable=False, default=0)
    clause = Column(String(64), nullable=False, default="")
    content = Column(Text, nullable=False)
    embedding_json = Column(Text, nullable=False, default="[]")
