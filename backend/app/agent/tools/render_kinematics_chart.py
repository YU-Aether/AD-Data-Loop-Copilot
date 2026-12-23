"""工具 3：render_kinematics_chart —— 提取接管前后 10 秒运动学时序数据。"""
from typing import Dict, List

from sqlalchemy.orm import Session

from ...db.models import CanKinematics, RoadtestTakeover


def render_kinematics_chart(db: Session, trip_id: str) -> Dict:
    """读取指定 Trip 的 CAN 时序并整理为图表数据结构（由 SSE chart 事件推送）。"""
    if not trip_id:
        return {"error": "trip_id 不能为空"}

    takeover = db.query(RoadtestTakeover).filter(RoadtestTakeover.trip_id == trip_id).first()
    if not takeover:
        return {"error": f"未找到 Trip {trip_id} 的接管记录"}

    rows: List[CanKinematics] = (
        db.query(CanKinematics)
        .filter(CanKinematics.trip_id == trip_id)
        .order_by(CanKinematics.t_offset_s.asc())
        .all()
    )
    if not rows:
        return {"error": f"Trip {trip_id} 暂无 CAN 时序数据"}

    time_s = [round(r.t_offset_s, 1) for r in rows]
    speed = [round(r.speed_kmh, 2) for r in rows]
    dist = [round(r.rel_dist_m, 2) for r in rows]
    # TTC 无风险时为 None，前端断线处理
    ttc = [round(r.ttc_s, 2) if r.ttc_s is not None else None for r in rows]
    brake = [round(r.brake_pressure or 0.0, 1) for r in rows]

    return {
        "trip_id": trip_id,
        "title": f"{trip_id} 接管前后 10 秒运动学曲线",
        "event_time_s": 0.0,
        "scenario_tag": takeover.scenario_tag,
        "takeover_level": takeover.takeover_level,
        "annotations": [
            {"t": 0.0, "label": f"人工接管 ({takeover.takeover_level})"},
        ],
        "summary": {
            "min_ttc_s": takeover.min_ttc_s,
            "speed_at_takeover_kmh": takeover.ego_speed_kmh,
            "min_rel_dist_m": min(dist),
        },
        "series": {
            "time_s": time_s,
            "speed_kmh": speed,
            "rel_dist_m": dist,
            "ttc_s": ttc,
            "brake_pressure_bar": brake,
        },
    }
