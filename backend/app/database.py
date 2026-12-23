"""SQLAlchemy 引擎与会话管理。"""
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
Base = declarative_base()


def _ensure_columns() -> None:
    """为已有 SQLite 库补充新增列（轻量迁移，幂等）。"""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "sim_issues" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("sim_issues")}
    additions = {
        "issue_type": "VARCHAR(32) NOT NULL DEFAULT 'sim_regression'",
        "assignee": "VARCHAR(64) NOT NULL DEFAULT ''",
        "sim_status": "VARCHAR(32) NOT NULL DEFAULT 'idle'",
        "sim_provider": "VARCHAR(32) NOT NULL DEFAULT ''",
        "sim_task_id": "VARCHAR(128) NOT NULL DEFAULT ''",
        "sim_result_json": "TEXT NOT NULL DEFAULT '{}'",
        "sim_log": "TEXT NOT NULL DEFAULT ''",
        "sim_dispatched_at": "DATETIME",
        "sim_finished_at": "DATETIME",
        "fix_plan": "TEXT NOT NULL DEFAULT ''",
        "fix_owner": "VARCHAR(64) NOT NULL DEFAULT ''",
        "fix_commit": "VARCHAR(64) NOT NULL DEFAULT ''",
        "fix_items_json": "TEXT NOT NULL DEFAULT '[]'",
        "fix_registered_at": "DATETIME",
        "baseline_result_json": "TEXT NOT NULL DEFAULT '{}'",
        "retest_count": "INTEGER NOT NULL DEFAULT 0",
        "retest_history_json": "TEXT NOT NULL DEFAULT '[]'",
    }
    with engine.begin() as conn:
        for name, ddl in additions.items():
            if name not in existing:
                conn.execute(text(f"ALTER TABLE sim_issues ADD COLUMN {name} {ddl}"))


def init_db() -> None:
    """建表（幂等）。"""
    from .db import models  # noqa: F401 确保模型已注册

    Base.metadata.create_all(bind=engine)
    _ensure_columns()


def get_db():
    """FastAPI 依赖：每请求一个会话。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
