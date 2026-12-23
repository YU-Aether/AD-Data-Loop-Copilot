"""数据接入路由：Webhook 推送、文件导入、HTTP 手动同步、同步状态查询。"""
import asyncio
import json
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from ..config import (
    NHTSA_ADS_URL,
    NHTSA_ADAS_URL,
    ROADTEST_API_URL,
    ROADTEST_SYNC_INTERVAL_S,
)
from ..database import get_db
from ..ingestion.nhtsa import fetch_nhtsa_records
from ..ingestion.normalizer import extract_records, parse_file
from ..ingestion.puller import fetch_remote_records
from ..ingestion.service import LAST_SYNC, _record_sync, ingest_records, sync_once

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.post("/takeovers")
async def ingest_takeovers_push(request: Request, db: Session = Depends(get_db)):
    """Webhook 推送入口：接受单条对象、对象数组或带 items/data/takeovers 包裹的 JSON。"""
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 非法 JSON 直接 400
        raise HTTPException(status_code=400, detail="请求体不是合法 JSON")
    records = extract_records(payload)
    if not records:
        raise HTTPException(status_code=400, detail="未在请求体中识别到接管记录（需为对象、数组或带 items/data/takeovers 字段）")
    result = ingest_records(db, records)
    return {"ok": True, **result}


@router.post("/takeovers/upload")
async def ingest_takeovers_upload(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """文件导入：支持 .json（数组/包裹对象）与 .csv（表头为字段名）。"""
    filename = file.filename or "records.json"
    lower = filename.lower()
    if not (lower.endswith(".json") or lower.endswith(".csv")):
        raise HTTPException(status_code=400, detail="仅支持导入 .json / .csv 文件")
    raw = await file.read()
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件不能超过 20MB")
    try:
        records = parse_file(filename, raw)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=f"文件解析失败：{exc}")
    if not records:
        raise HTTPException(status_code=400, detail="文件中未解析出任何记录")
    result = ingest_records(db, records)
    return {"ok": True, "filename": filename, **result}


@router.post("/sync")
async def trigger_sync():
    """手动触发一次 HTTP 拉取同步。"""
    if not ROADTEST_API_URL:
        raise HTTPException(status_code=400, detail="未配置 AD_ROADTEST_API_URL，请先在 .env 中填写路测平台接口地址")
    try:
        records = await asyncio.to_thread(fetch_remote_records)
    except Exception as exc:  # noqa: BLE001 拉取失败返回 502 与原因
        raise HTTPException(status_code=502, detail=f"拉取路测平台数据失败：{type(exc).__name__}: {exc}")

    def _save() -> Dict[str, Any]:
        from ..database import SessionLocal

        db = SessionLocal()
        try:
            return ingest_records(db, records)
        finally:
            db.close()

    summary = await asyncio.to_thread(_save)
    from ..ingestion.service import _record_sync

    state = _record_sync(True, f"同步成功，共 {len(records)} 条", summary)
    return {"ok": True, **state}


@router.post("/sync/nhtsa")
async def trigger_nhtsa_sync(source: str = "ADS"):
    """从 NHTSA SGO 公开 CSV 拉取真实事故记录并入库。source 取 ADS 或 ADAS。"""
    system = (source or "ADS").strip().upper()
    if system not in ("ADS", "ADAS"):
        raise HTTPException(status_code=400, detail="source 仅支持 ADS 或 ADAS")
    try:
        records = await asyncio.to_thread(fetch_nhtsa_records, system)
    except Exception as exc:  # noqa: BLE001 外部拉取失败返回 502
        raise HTTPException(status_code=502, detail=f"拉取 NHTSA 数据失败：{type(exc).__name__}: {exc}")

    def _save() -> Dict[str, Any]:
        from ..database import SessionLocal

        db = SessionLocal()
        try:
            return ingest_records(db, records)
        finally:
            db.close()

    summary = await asyncio.to_thread(_save)
    state = _record_sync(True, f"NHTSA {system} 同步成功，共 {len(records)} 条原始记录", summary)
    return {"ok": True, "source": system, **state}


@router.get("/status")
def ingest_status():
    """查看接入配置与最近一次同步结果。"""
    return {
        "remote_api_configured": bool(ROADTEST_API_URL),
        "sync_interval_s": ROADTEST_SYNC_INTERVAL_S,
        "nhtsa_urls": {"ADS": NHTSA_ADS_URL, "ADAS": NHTSA_ADAS_URL},
        "last_sync": LAST_SYNC,
    }
