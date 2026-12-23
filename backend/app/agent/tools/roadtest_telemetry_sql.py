"""工具 2：roadtest_telemetry_sql —— 路测接管日志与 CAN 摘要安全查询。

仅允许预定义查询类型（白名单），参数全部绑定，杜绝 SQL 注入。
"""
import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

ALLOWED_QUERY_TYPES = {
    "scenario_topn",      # 接管率 Top N 场景 + 天气分布
    "takeover_detail",    # 单次接管详情（按 trip_id）
    "filter_takeovers",   # 多条件筛选
    "ttc_stats",          # TTC 统计
    "level_distribution", # 接管等级分布
}


def _row_to_dict(row) -> Dict[str, Any]:
    data = dict(row._mapping)
    if "can_summary_json" in data and data["can_summary_json"]:
        try:
            data["can_summary"] = json.loads(data["can_summary_json"])
        except (ValueError, TypeError):
            data["can_summary"] = {}
    data.pop("can_summary_json", None)
    if "occurred_at" in data and data["occurred_at"] is not None:
        data["occurred_at"] = str(data["occurred_at"]).split(".")[0]
    return data


def roadtest_telemetry_sql(
    db: Session,
    query_type: str = "scenario_topn",
    trip_id: Optional[str] = None,
    weather: Optional[str] = None,
    lighting: Optional[str] = None,
    level: Optional[str] = None,
    trigger_reason: Optional[str] = None,
    limit: int = 5,
) -> Dict:
    """安全查询路测接管日志表。"""
    if query_type not in ALLOWED_QUERY_TYPES:
        return {
            "error": f"不支持的 query_type: {query_type}，可选: {sorted(ALLOWED_QUERY_TYPES)}",
            "rows": [],
        }
    limit = max(1, min(int(limit or 5), 50))

    if query_type == "scenario_topn":
        sql = text(
            """
            SELECT trigger_reason,
                   COUNT(*) AS takeover_count,
                   ROUND(AVG(min_ttc_s), 2) AS avg_min_ttc_s,
                   ROUND(MIN(min_ttc_s), 2) AS worst_ttc_s,
                   GROUP_CONCAT(DISTINCT weather) AS weathers,
                   SUM(CASE WHEN weather IN ('雨','暴雨','雪','雾') THEN 1 ELSE 0 END) AS bad_weather_count,
                   SUM(CASE WHEN lighting = '夜间' THEN 1 ELSE 0 END) AS night_count,
                   SUM(CASE WHEN takeover_level = 'P0' THEN 1 ELSE 0 END) AS p0_count,
                   SUM(CASE WHEN takeover_level = 'P1' THEN 1 ELSE 0 END) AS p1_count
            FROM roadtest_takeovers
            GROUP BY trigger_reason
            ORDER BY takeover_count DESC, p0_count DESC
            LIMIT :limit
            """
        )
        rows = [_row_to_dict(r) for r in db.execute(sql, {"limit": limit}).fetchall()]
        total = db.execute(text("SELECT COUNT(*) FROM roadtest_takeovers")).scalar() or 0
        return {"query_type": query_type, "total_takeovers": total, "rows": rows}

    if query_type == "takeover_detail":
        if not trip_id:
            return {"error": "takeover_detail 需要提供 trip_id", "rows": []}
        sql = text("SELECT * FROM roadtest_takeovers WHERE trip_id = :trip_id LIMIT 1")
        rows = [_row_to_dict(r) for r in db.execute(sql, {"trip_id": trip_id}).fetchall()]
        return {"query_type": query_type, "trip_id": trip_id, "rows": rows}

    if query_type == "filter_takeovers":
        conditions: List[str] = []
        params: Dict[str, Any] = {"limit": limit}
        if weather:
            conditions.append("weather = :weather")
            params["weather"] = weather
        if lighting:
            conditions.append("lighting = :lighting")
            params["lighting"] = lighting
        if level:
            conditions.append("takeover_level = :level")
            params["level"] = level
        if trigger_reason:
            conditions.append("trigger_reason LIKE :trigger_reason")
            params["trigger_reason"] = f"%{trigger_reason}%"
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = text(
            f"""
            SELECT trip_id, occurred_at, city, weather, lighting, road_type,
                   takeover_level, trigger_reason, scenario_tag,
                   ego_speed_kmh, min_ttc_s, duration_s, description, can_summary_json
            FROM roadtest_takeovers
            {where}
            ORDER BY occurred_at DESC
            LIMIT :limit
            """
        )
        rows = [_row_to_dict(r) for r in db.execute(sql, params).fetchall()]
        return {"query_type": query_type, "filters": {
            "weather": weather, "lighting": lighting, "level": level, "trigger_reason": trigger_reason,
        }, "rows": rows}

    if query_type == "ttc_stats":
        sql = text(
            """
            SELECT takeover_level,
                   COUNT(*) AS count,
                   ROUND(AVG(min_ttc_s), 2) AS avg_ttc_s,
                   ROUND(MIN(min_ttc_s), 2) AS min_ttc_s,
                   ROUND(MAX(min_ttc_s), 2) AS max_ttc_s,
                   SUM(CASE WHEN min_ttc_s < 1.0 THEN 1 ELSE 0 END) AS critical_ttc_count
            FROM roadtest_takeovers
            GROUP BY takeover_level
            ORDER BY takeover_level ASC
            """
        )
        rows = [_row_to_dict(r) for r in db.execute(sql).fetchall()]
        return {"query_type": query_type, "rows": rows}

    # level_distribution
    sql = text(
        """
        SELECT takeover_level, COUNT(*) AS count
        FROM roadtest_takeovers
        GROUP BY takeover_level
        ORDER BY takeover_level ASC
        """
    )
    rows = [_row_to_dict(r) for r in db.execute(sql).fetchall()]
    return {"query_type": query_type, "rows": rows}
