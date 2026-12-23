"""pytest 公共夹具：在导入 app 之前把数据库指向临时目录，保证测试不污染真实数据。"""
import json
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# 必须在导入 app.* 之前设置：config.py 在 import 时读取环境变量
_TMP_DATA_DIR = tempfile.mkdtemp(prefix="ad_dataloop_test_")
os.environ["AD_DATA_DIR"] = _TMP_DATA_DIR
os.environ.pop("AD_DATABASE_URL", None)
os.environ["AD_LLM_API_KEY"] = ""
os.environ["AD_SIM_AUTO_DISPATCH"] = "true"
os.environ.pop("AD_SIM_PLATFORM_URL", None)
os.environ.pop("AD_ROADTEST_API_URL", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def db():
    """每个用例前重建全部表，保证用例间数据隔离。"""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db):
    with TestClient(app) as c:
        yield c


def make_takeover(trip_id: str = "TRIP-20261101-01", **overrides):
    """构造一条可通过 /api/ingest/takeovers 接入的标准接管记录。"""
    payload = {
        "trip_id": trip_id,
        "occurred_at": "2026-11-01T08:30:00",
        "takeover_level": "P1",
        "trigger_reason": "行人横穿",
        "city": "上海",
        "weather": "雨",
        "lighting": "白天",
        "road_type": "城市道路",
        "ego_speed_kmh": 55,
        "min_ttc_s": 1.3,
        "duration_s": 6,
        "kinematics": {
            "series": {
                "time_s": [-2, -1, 0, 1, 2],
                "speed_kmh": [55, 54, 50, 30, 10],
                "rel_dist_m": [30, 24, 18, 14, 11],
                "ttc_s": [2.0, 1.6, 1.3, None, None],
                "brake_pressure_bar": [0, 0, 8, 45, 80],
            }
        },
        "can_summary": {
            "rain_mm_h": 12,
            "visibility_m": 80,
            "ambient_lux": 300,
            "road_mu": 0.8,
        },
    }
    payload.update(overrides)
    return payload


def parse_sse(text: str):
    """把 SSE 响应文本解析为 [(event, data), ...]。"""
    events = []
    event = None
    for line in text.splitlines():
        if line.startswith("event: "):
            event = line[len("event: "):].strip()
        elif line.startswith("data: ") and event:
            events.append((event, json.loads(line[len("data: "):])))
            event = None
    return events
