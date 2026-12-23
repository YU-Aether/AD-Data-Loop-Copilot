"""外部路测数据标准化：兼容不同平台的字段命名，统一映射为本地表结构。"""
import csv
import io
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# 字段别名：按顺序尝试取值（兼容蛇形/驼峰/常见平台命名）
ALIASES: Dict[str, List[str]] = {
    "trip_id": ["trip_id", "tripId", "trip", "trip_no", "tripNo", "id", "record_id"],
    "occurred_at": [
        "occurred_at", "occurredAt", "timestamp", "time", "takeover_time",
        "takeoverTime", "start_time", "startTime", "event_time", "eventTime",
    ],
    "city": ["city", "城市"],
    "weather": ["weather", "天气"],
    "lighting": ["lighting", "light", "光照", "光照条件"],
    "road_type": ["road_type", "roadType", "road", "道路类型"],
    "takeover_level": ["takeover_level", "takeoverLevel", "level", "priority", "接管等级"],
    "trigger_reason": ["trigger_reason", "triggerReason", "reason", "trigger", "触发原因"],
    "scenario_tag": ["scenario_tag", "scenarioTag", "scenario", "tag", "场景标签"],
    "ego_speed_kmh": ["ego_speed_kmh", "egoSpeedKmh", "ego_speed", "speed_kmh", "speed"],
    "min_ttc_s": ["min_ttc_s", "minTtcS", "min_ttc", "minTtc", "ttc", "minTtcSec"],
    "duration_s": ["duration_s", "durationS", "duration"],
    "description": ["description", "desc", "描述", "summary"],
    "can_summary": ["can_summary", "canSummary", "can", "signals"],
    "kinematics": ["kinematics", "series", "can_series", "canSeries", "points", "timeline"],
}

ALLOWED_LEVELS = {"P0", "P1", "P2", "P3"}

# CAN 时序点字段别名
KINEMATICS_ALIASES: Dict[str, List[str]] = {
    "t_offset_s": ["t_offset_s", "tOffsetS", "t", "time", "time_s", "ts", "offset"],
    "speed_kmh": ["speed_kmh", "speedKmh", "speed", "ego_speed_kmh", "v"],
    "rel_dist_m": ["rel_dist_m", "relDistM", "rel_dist", "distance", "dist"],
    "ttc_s": ["ttc_s", "ttcS", "ttc"],
    "brake_pressure": ["brake_pressure", "brakePressure", "brake", "brake_pressure_bar"],
    "steering_angle": ["steering_angle", "steeringAngle", "steer", "steering"],
}


def _pick(data: Dict[str, Any], key: str, default: Any = None) -> Any:
    for alias in ALIASES.get(key, [key]):
        if alias in data and data[alias] not in (None, ""):
            return data[alias]
    return default


def _pick_point(data: Dict[str, Any], key: str, default: Any = None) -> Any:
    for alias in KINEMATICS_ALIASES.get(key, [key]):
        if alias in data and data[alias] not in (None, ""):
            return data[alias]
    return default


def _to_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_time(value: Any) -> Optional[datetime]:
    """解析 ISO8601 / 'YYYY-MM-DD HH:MM:SS' / Unix 秒或毫秒时间戳。"""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:  # 毫秒
            ts /= 1000.0
        return datetime.utcfromtimestamp(ts)
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return parse_time(int(text))
    normalized = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is not None:
            dt = dt.astimezone(tz=None).replace(tzinfo=None)
        return dt
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def normalize_kinematics(raw: Any) -> List[Dict[str, Any]]:
    """将多种形态的 CAN 时序数据统一为点列表。

    支持：
    - [{t_offset_s, speed_kmh, rel_dist_m, ttc_s, brake_pressure, steering_angle}, ...]
    - {"series": {"time_s": [...], "speed_kmh": [...], ...}}
    - {"time_s": [...], "speed_kmh": [...], ...}
    """
    if not raw:
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if isinstance(raw, dict):
        series = raw.get("series") if isinstance(raw.get("series"), dict) else raw
        times = series.get("time_s") or series.get("t_offset_s") or series.get("time")
        if not isinstance(times, list):
            return []
        speed = series.get("speed_kmh") or series.get("speed") or []
        dist = series.get("rel_dist_m") or series.get("rel_dist") or []
        ttc = series.get("ttc_s") or series.get("ttc") or []
        brake = series.get("brake_pressure_bar") or series.get("brake_pressure") or []
        steer = series.get("steering_angle") or []
        points: List[Dict[str, Any]] = []
        for i, t in enumerate(times):
            points.append({
                "t_offset_s": _to_float(t),
                "speed_kmh": _to_float(speed[i] if i < len(speed) else None, 0.0),
                "rel_dist_m": _to_float(dist[i] if i < len(dist) else None, 0.0),
                "ttc_s": _to_float(ttc[i] if i < len(ttc) else None),
                "brake_pressure": _to_float(brake[i] if i < len(brake) else None, 0.0),
                "steering_angle": _to_float(steer[i] if i < len(steer) else None),
            })
        return [p for p in points if p["t_offset_s"] is not None]
    if isinstance(raw, list):
        points = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            t = _to_float(_pick_point(item, "t_offset_s"))
            if t is None:
                continue
            points.append({
                "t_offset_s": t,
                "speed_kmh": _to_float(_pick_point(item, "speed_kmh"), 0.0),
                "rel_dist_m": _to_float(_pick_point(item, "rel_dist_m"), 0.0),
                "ttc_s": _to_float(_pick_point(item, "ttc_s")),
                "brake_pressure": _to_float(_pick_point(item, "brake_pressure"), 0.0),
                "steering_angle": _to_float(_pick_point(item, "steering_angle")),
            })
        return points
    return []


def normalize_takeover(raw: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """标准化单条接管记录，返回 (item, error)。item 含 kinematics 列表。"""
    if not isinstance(raw, dict):
        return None, "记录不是 JSON 对象"
    trip_id = _pick(raw, "trip_id")
    if not trip_id:
        return None, "缺少 trip_id"
    trip_id = str(trip_id).strip()

    occurred_at = parse_time(_pick(raw, "occurred_at"))
    if occurred_at is None:
        return None, f"{trip_id}: 缺少或无法解析 occurred_at"

    level = str(_pick(raw, "takeover_level", "P2")).strip().upper()
    if level not in ALLOWED_LEVELS:
        level = "P2"

    weather = str(_pick(raw, "weather", "未知")).strip() or "未知"
    lighting = str(_pick(raw, "lighting", "未知")).strip() or "未知"
    trigger_reason = str(_pick(raw, "trigger_reason", "未分类")).strip() or "未分类"
    scenario_tag = str(_pick(raw, "scenario_tag") or f"{trigger_reason} + {weather}").strip()

    can_summary = _pick(raw, "can_summary", {})
    if isinstance(can_summary, str):
        try:
            can_summary = json.loads(can_summary)
        except ValueError:
            can_summary = {}
    if not isinstance(can_summary, dict):
        can_summary = {}

    item = {
        "trip_id": trip_id,
        "occurred_at": occurred_at,
        "city": str(_pick(raw, "city", "未知")).strip() or "未知",
        "weather": weather,
        "lighting": lighting,
        "road_type": str(_pick(raw, "road_type", "未知")).strip() or "未知",
        "takeover_level": level,
        "trigger_reason": trigger_reason,
        "scenario_tag": scenario_tag,
        "ego_speed_kmh": _to_float(_pick(raw, "ego_speed_kmh"), 0.0) or 0.0,
        "min_ttc_s": _to_float(_pick(raw, "min_ttc_s"), 0.0) or 0.0,
        "duration_s": _to_float(_pick(raw, "duration_s"), 0.0) or 0.0,
        "description": str(_pick(raw, "description", "")).strip(),
        "can_summary_json": json.dumps(can_summary, ensure_ascii=False),
        "kinematics": normalize_kinematics(_pick(raw, "kinematics")),
    }
    return item, None


def extract_records(payload: Any) -> List[Any]:
    """从任意响应包裹结构中提取记录列表（list / {items} / {data} / {takeovers} / {records}）。"""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("items", "data", "takeovers", "records", "results", "list"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                nested = extract_records(value)
                if nested:
                    return nested
        if "trip_id" in payload or "tripId" in payload:
            return [payload]
    return []


def parse_file(filename: str, raw: bytes) -> List[Any]:
    """解析上传的 JSON / CSV 文件为原始记录列表。"""
    lower = (filename or "").lower()
    if lower.endswith(".csv"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gbk")
        reader = csv.DictReader(io.StringIO(text))
        return [dict(row) for row in reader]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gbk")
    payload = json.loads(text)
    return extract_records(payload)
