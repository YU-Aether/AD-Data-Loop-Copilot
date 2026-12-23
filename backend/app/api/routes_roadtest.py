"""路测接管记录与 CAN 时序路由。"""
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..db.models import CanKinematics, RoadtestTakeover
from ..db.schemas import TakeoverOut

router = APIRouter(prefix="/api/roadtest", tags=["roadtest"])


def _takeover_to_out(row: RoadtestTakeover) -> TakeoverOut:
    try:
        summary = json.loads(row.can_summary_json or "{}")
    except (ValueError, TypeError):
        summary = {}
    return TakeoverOut(
        id=row.id,
        trip_id=row.trip_id,
        occurred_at=row.occurred_at,
        city=row.city,
        weather=row.weather,
        lighting=row.lighting,
        road_type=row.road_type,
        takeover_level=row.takeover_level,
        trigger_reason=row.trigger_reason,
        scenario_tag=row.scenario_tag,
        ego_speed_kmh=row.ego_speed_kmh,
        min_ttc_s=row.min_ttc_s,
        duration_s=row.duration_s,
        description=row.description,
        can_summary=summary if isinstance(summary, dict) else {},
    )


@router.get("/takeovers", response_model=List[TakeoverOut])
def list_takeovers(
    weather: Optional[str] = Query(default=None),
    lighting: Optional[str] = Query(default=None),
    level: Optional[str] = Query(default=None),
    trigger_reason: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(RoadtestTakeover)
    if weather:
        q = q.filter(RoadtestTakeover.weather == weather)
    if lighting:
        q = q.filter(RoadtestTakeover.lighting == lighting)
    if level:
        q = q.filter(RoadtestTakeover.takeover_level == level)
    if trigger_reason:
        q = q.filter(RoadtestTakeover.trigger_reason.like(f"%{trigger_reason}%"))
    rows = q.order_by(RoadtestTakeover.occurred_at.desc()).limit(limit).all()
    return [_takeover_to_out(r) for r in rows]


@router.get("/takeovers/{trip_id}", response_model=TakeoverOut)
def get_takeover(trip_id: str, db: Session = Depends(get_db)):
    row = db.query(RoadtestTakeover).filter(RoadtestTakeover.trip_id == trip_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="未找到该 Trip 接管记录")
    return _takeover_to_out(row)


@router.get("/kinematics/{trip_id}")
def get_kinematics(trip_id: str, db: Session = Depends(get_db)):
    row = db.query(RoadtestTakeover).filter(RoadtestTakeover.trip_id == trip_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="未找到该 Trip 接管记录")
    points = (
        db.query(CanKinematics)
        .filter(CanKinematics.trip_id == trip_id)
        .order_by(CanKinematics.t_offset_s.asc())
        .all()
    )
    return {
        "trip_id": trip_id,
        "scenario_tag": row.scenario_tag,
        "takeover_level": row.takeover_level,
        "event_time_s": 0.0,
        "series": {
            "time_s": [round(p.t_offset_s, 1) for p in points],
            "speed_kmh": [round(p.speed_kmh, 2) for p in points],
            "rel_dist_m": [round(p.rel_dist_m, 2) for p in points],
            "ttc_s": [round(p.ttc_s, 2) if p.ttc_s is not None else None for p in points],
            "brake_pressure_bar": [round(p.brake_pressure or 0.0, 1) for p in points],
        },
    }
