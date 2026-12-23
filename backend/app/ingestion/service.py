"""路测数据入库服务：接管记录 upsert + CAN 时序替换 + 同步状态记录。"""
from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..db.models import CanKinematics, RoadtestTakeover
from .normalizer import normalize_takeover

# 最近一次同步状态（进程内）
LAST_SYNC: Dict[str, Any] = {
    "ok": None,
    "at": None,
    "message": "尚未同步",
    "received": 0,
    "created": 0,
    "updated": 0,
    "skipped": 0,
    "kinematics_points": 0,
    "errors": [],
}


def ingest_records(db: Session, raw_records: List[Any]) -> Dict[str, Any]:
    """批量标准化并 upsert 接管记录；带 kinematics 时整体替换该 trip 的时序数据。"""
    created = 0
    updated = 0
    skipped = 0
    kinematics_points = 0
    errors: List[str] = []

    for raw in raw_records:
        item, err = normalize_takeover(raw)
        if err:
            skipped += 1
            if len(errors) < 20:
                errors.append(err)
            continue

        trip_id = item["trip_id"]
        fields = {k: v for k, v in item.items() if k != "kinematics"}
        existing = db.query(RoadtestTakeover).filter(RoadtestTakeover.trip_id == trip_id).first()
        if existing:
            for key, value in fields.items():
                setattr(existing, key, value)
            updated += 1
        else:
            db.add(RoadtestTakeover(**fields))
            created += 1

        points = item["kinematics"]
        if points:
            db.query(CanKinematics).filter(CanKinematics.trip_id == trip_id).delete()
            db.add_all([
                CanKinematics(
                    trip_id=trip_id,
                    t_offset_s=p["t_offset_s"],
                    speed_kmh=p["speed_kmh"],
                    rel_dist_m=p["rel_dist_m"],
                    ttc_s=p["ttc_s"],
                    brake_pressure=p["brake_pressure"],
                    steering_angle=p["steering_angle"],
                )
                for p in points
            ])
            kinematics_points += len(points)

    db.commit()
    return {
        "received": len(raw_records),
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "kinematics_points": kinematics_points,
        "errors": errors,
    }


def _record_sync(ok: bool, message: str, summary: Dict[str, Any] | None = None) -> Dict[str, Any]:
    summary = summary or {}
    LAST_SYNC.update({
        "ok": ok,
        "at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "message": message,
        "received": int(summary.get("received", 0)),
        "created": int(summary.get("created", 0)),
        "updated": int(summary.get("updated", 0)),
        "skipped": int(summary.get("skipped", 0)),
        "kinematics_points": int(summary.get("kinematics_points", 0)),
        "errors": summary.get("errors", []),
    })
    return dict(LAST_SYNC)


def sync_once() -> Dict[str, Any]:
    """从配置的 HTTP 接口拉取一次数据并入库，返回同步结果（不抛异常）。"""
    from .puller import fetch_remote_records

    db = SessionLocal()
    try:
        records = fetch_remote_records()
        summary = ingest_records(db, records)
        return _record_sync(True, f"同步成功，共 {len(records)} 条", summary)
    except Exception as exc:  # noqa: BLE001 同步失败需记录到状态而非崩溃
        return _record_sync(False, f"{type(exc).__name__}: {exc}")
    finally:
        db.close()
