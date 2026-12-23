"""NHTSA SGO 公开事故数据适配器。

数据源：美国国家公路交通安全管理局（NHTSA）Standing General Order on Crash Reporting
公开 CSV（ADS / ADAS / Other），页面：
https://www.nhtsa.gov/laws-regulations/standing-general-order-crash-reporting

与本地路测接管表字段差异：
- 无 TTC / duration / CAN 时序 → 对应字段填 0，不编造；
- 日期为 MMM-YYYY（如 OCT-2026），时间为 HH:MM；
- 速度单位为 MPH，映射为 km/h；
- 原始字段完整保存在 can_summary_json 中，供后续回溯。
"""
import csv
import io
import json
import urllib.request
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from ..config import NHTSA_ADS_URL, NHTSA_ADAS_URL, NHTSA_TIMEOUT_S

MONTHS = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}

WEATHER_FLAGS: List[Tuple[str, str]] = [
    ("Weather - Severe Hurricane", "暴雨"),
    ("Weather - Snow", "雪"),
    ("Weather - Fog/Smoke/Haze", "雾"),
    ("Weather - Rain", "雨"),
    ("Weather - Severe Wind", "大风"),
    ("Weather - Dust Storm", "沙尘"),
    ("Weather - Cloudy", "阴"),
    ("Weather - Partly Cloudy", "多云"),
    ("Weather - Clear", "晴"),
    ("Weather - Structure-Indoor", "室内"),
]

ROAD_TYPE_MAP = {
    "street": "城市道路",
    "intersection": "交叉口",
    "highway / freeway": "高速公路",
    "parking lot": "停车场",
    "parking garage": "停车楼",
    "traffic circle": "环岛",
    "rural road": "乡村道路",
    "unpaved road": "非铺装道路",
    "unknown": "未知",
    "": "未知",
}

SYSTEM_LABEL = {"ADS": "ADS", "ADAS": "ADAS"}


def _cell(row: Dict[str, Any], key: str) -> str:
    return str(row.get(key) or "").strip()


def _is_flag(row: Dict[str, Any], key: str) -> bool:
    return _cell(row, key).upper() == "Y"


def parse_incident_time(date_text: str, time_text: str) -> Optional[datetime]:
    """解析 'OCT-2026' + '14:35' → datetime；时间缺失则取当月 1 日 00:00。"""
    parts = (date_text or "").strip().upper().replace("/", "-").split("-")
    if len(parts) != 2:
        return None
    month = MONTHS.get(parts[0][:3])
    try:
        year = int(parts[1])
    except ValueError:
        return None
    if not month:
        return None
    hour = minute = 0
    t = (time_text or "").strip()
    if t:
        pieces = t.replace(".", ":").split(":")
        try:
            hour = min(23, max(0, int(pieces[0])))
            minute = min(59, max(0, int(pieces[1]) if len(pieces) > 1 else 0))
        except ValueError:
            hour = minute = 0
    return datetime(year, month, 1, hour, minute)


def _weather(row: Dict[str, Any]) -> str:
    # 优先级：恶劣天气 > 中低优先级；与 roadtest_telemetry_sql 的 bad_weather 取值（雨/暴雨/雪/雾）对齐
    for flag, label in WEATHER_FLAGS:
        if _is_flag(row, flag):
            return label
    return "未知"


def _lighting(row: Dict[str, Any]) -> str:
    hour_text = _cell(row, "Incident Time (24:00)")
    if not hour_text:
        return "未知"
    head = hour_text.split(":")[0]
    if not head.isdigit():
        return "未知"
    hour = int(head)
    if hour < 6 or hour >= 19:
        return "夜间"
    if hour in (6, 7, 17, 18):
        return "黄昏/黎明"
    return "白天"


def _level(row: Dict[str, Any]) -> str:
    injury = _cell(row, "Highest Injury Severity Alleged").lower()
    if "fatality" in injury:
        return "P0"
    if "serious" in injury:
        return "P1"
    if "moderate" in injury or "minor" in injury:
        return "P2"
    return "P3"


def _trigger_reason(row: Dict[str, Any]) -> str:
    crash_with = _cell(row, "Crash With") or "Unknown"
    if crash_with.startswith("Non-Motorist"):
        return f"VRU 碰撞（{crash_with.replace('Non-Motorist: ', '')}）"
    if crash_with == "Other Fixed Object" or crash_with == "Pole / Tree":
        return "固定物 / 路侧设施碰撞"
    if crash_with in ("Unknown", ""):
        return "碰撞对象未知"
    return f"碰撞对象：{crash_with}"


def _speed_kmh(row: Dict[str, Any]) -> float:
    raw = _cell(row, "SV Precrash Speed (MPH)")
    if not raw:
        return 0.0
    try:
        return round(float(raw) * 1.60934, 1)
    except ValueError:
        return 0.0


def _city(row: Dict[str, Any]) -> str:
    city = _cell(row, "City")
    state = _cell(row, "State")
    if city:
        return f"{city}, {state}".strip(", ")
    return state or "未知"


def adapt_row(row: Dict[str, Any], system: str) -> Optional[Dict[str, Any]]:
    """将一行 NHTSA CSV 记录映射为 normalizer 可接受的接管记录。"""
    report_id = _cell(row, "Report ID")
    if not report_id:
        return None
    version = _cell(row, "Report Version") or "1"
    occurred_at = parse_incident_time(_cell(row, "Incident Date"), _cell(row, "Incident Time (24:00)"))
    if occurred_at is None:
        return None

    trip_id = f"NHTSA-{system}-{report_id}-v{version}"
    weather = _weather(row)
    lighting = _lighting(row)
    road_type = ROAD_TYPE_MAP.get(_cell(row, "Roadway Type").lower(), _cell(row, "Roadway Type") or "未知")
    trigger = _trigger_reason(row)
    injury = _cell(row, "Highest Injury Severity Alleged") or "Unknown"
    crash_with = _cell(row, "Crash With") or "Unknown"
    within_odd = _cell(row, "Within ODD?") or "Unknown"
    narrative = _cell(row, "Narrative")
    description = narrative[:1200] if narrative else f"{system} 事故报告（{report_id}）"

    summary = {
        "source": "NHTSA SGO",
        "report_id": report_id,
        "report_version": version,
        "reporting_entity": _cell(row, "Reporting Entity"),
        "make": _cell(row, "Make"),
        "model": _cell(row, "Model"),
        "incident_date": _cell(row, "Incident Date"),
        "incident_time": _cell(row, "Incident Time (24:00)"),
        "city": _cell(row, "City"),
        "state": _cell(row, "State"),
        "roadway_type": _cell(row, "Roadway Type"),
        "crash_with": crash_with,
        "injury": injury,
        "sv_pre_crash_movement": _cell(row, "SV Pre-Crash Movement"),
        "speed_mph": _cell(row, "SV Precrash Speed (MPH)"),
        "within_odd": within_odd,
        "weather_flags": {flag: _cell(row, flag) for flag, _ in WEATHER_FLAGS if _cell(row, flag)},
        "roadway_flags": {k: v for k, v in row.items() if k.startswith("Roadway-") and str(v).strip().upper() == "Y"},
        "narrative": narrative,
    }

    return {
        "trip_id": trip_id,
        "occurred_at": occurred_at.strftime("%Y-%m-%d %H:%M:%S"),
        "city": _city(row),
        "weather": weather,
        "lighting": lighting,
        "road_type": road_type,
        "takeover_level": _level(row),
        "trigger_reason": trigger,
        "scenario_tag": f"{trigger} + {weather}",
        "ego_speed_kmh": _speed_kmh(row),
        "min_ttc_s": 0.0,
        "duration_s": 0.0,
        "description": description,
        "can_summary": summary,
        "kinematics": [],
    }


def parse_nhtsa_csv(raw_bytes: bytes, system: str) -> List[Dict[str, Any]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    rows = csv.DictReader(io.StringIO(text))
    records: List[Dict[str, Any]] = []
    for row in rows:
        record = adapt_row(row, system)
        if record:
            records.append(record)
    return records


def fetch_csv(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv,*/*"})
    with urllib.request.urlopen(req, timeout=NHTSA_TIMEOUT_S) as resp:
        return resp.read()


def fetch_nhtsa_records(source: str = "ADS", url: Optional[str] = None) -> List[Dict[str, Any]]:
    """拉取并解析 NHTSA 公开 CSV。source: ADS / ADAS。"""
    system = (source or "ADS").strip().upper()
    target = url or (NHTSA_ADAS_URL if system == "ADAS" else NHTSA_ADS_URL)
    raw = fetch_csv(target)
    return parse_nhtsa_csv(raw, system)
