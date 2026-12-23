"""仿真工单路由：工单 CRUD + 仿真下发 + 平台回调（形成 工单 → 回放 → 结果回写 闭环）。"""
import json
from typing import Any, Dict, List

from fastapi import APIRouter, Body, Depends, HTTPException, Header
from sqlalchemy.orm import Session

from ..agent.tools.create_sim_issue import ISSUE_TYPES, create_sim_issue
from ..config import SIM_CALLBACK_TOKEN
from ..database import get_db
from ..db.models import SimIssue
from ..db.schemas import SimFixRegister, SimIssueCreate, SimIssueOut
from ..simulation.executor import (
    apply_callback,
    dispatch_issue,
    fix_catalog,
    platform_info,
    register_fix,
)

router = APIRouter(prefix="/api/sim-issues", tags=["sim-issues"])

ALLOWED_STATUS = {"open", "in_progress", "resolved", "closed"}


def issue_to_out(issue: SimIssue) -> SimIssueOut:
    try:
        tags = json.loads(issue.scenario_tags or "[]")
        if not isinstance(tags, list):
            tags = []
    except (ValueError, TypeError):
        tags = []
    try:
        sim_result = json.loads(issue.sim_result_json or "{}")
        if not isinstance(sim_result, dict):
            sim_result = {}
    except (ValueError, TypeError):
        sim_result = {}
    try:
        fix_items = json.loads(issue.fix_items_json or "[]")
        if not isinstance(fix_items, list):
            fix_items = []
    except (ValueError, TypeError):
        fix_items = []
    try:
        baseline_result = json.loads(issue.baseline_result_json or "{}")
        if not isinstance(baseline_result, dict):
            baseline_result = {}
    except (ValueError, TypeError):
        baseline_result = {}
    try:
        retest_history = json.loads(issue.retest_history_json or "[]")
        if not isinstance(retest_history, list):
            retest_history = []
    except (ValueError, TypeError):
        retest_history = []
    return SimIssueOut(
        id=issue.id,
        trip_id=issue.trip_id,
        issue_type=issue.issue_type or "sim_regression",
        assignee=issue.assignee or "",
        scenario_tags=[str(t) for t in tags],
        module=issue.module,
        priority=issue.priority,
        title=issue.title,
        description=issue.description,
        status=issue.status,
        sim_status=issue.sim_status or "idle",
        sim_provider=issue.sim_provider or "",
        sim_task_id=issue.sim_task_id or "",
        sim_result=sim_result,
        sim_log=issue.sim_log or "",
        sim_dispatched_at=issue.sim_dispatched_at,
        sim_finished_at=issue.sim_finished_at,
        fix_plan=issue.fix_plan or "",
        fix_owner=issue.fix_owner or "",
        fix_commit=issue.fix_commit or "",
        fix_items=[str(k) for k in fix_items],
        fix_registered_at=issue.fix_registered_at,
        baseline_result=baseline_result,
        retest_count=int(issue.retest_count or 0),
        retest_history=retest_history,
        created_at=issue.created_at,
    )


@router.get("/platform/status")
def get_platform_status():
    """返回当前仿真执行方式：外部平台已配置 / 内置规则化回放执行器，以及可登记的修复项目录与工单类型目录。"""
    info = platform_info()
    info["fix_catalog"] = fix_catalog()
    info["issue_types"] = ISSUE_TYPES
    return info


@router.get("/types")
def list_issue_types():
    """返回支持的工单处置类型目录。"""
    return {"types": ISSUE_TYPES}


@router.get("", response_model=List[SimIssueOut])
def list_issues(db: Session = Depends(get_db)):
    rows = db.query(SimIssue).order_by(SimIssue.created_at.desc(), SimIssue.id.desc()).all()
    return [issue_to_out(r) for r in rows]


@router.post("", response_model=SimIssueOut)
def create_issue(payload: SimIssueCreate, db: Session = Depends(get_db)):
    result = create_sim_issue(
        db,
        trip_id=payload.trip_id,
        issue_type=payload.issue_type,
        assignee=payload.assignee,
        scenario_tags=payload.scenario_tags,
        module=payload.module,
        priority=payload.priority,
        title=payload.title,
        description=payload.description,
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    issue = db.query(SimIssue).filter(SimIssue.id == result["id"]).first()
    return issue_to_out(issue)


@router.get("/{issue_id}", response_model=SimIssueOut)
def get_issue(issue_id: int, db: Session = Depends(get_db)):
    issue = db.query(SimIssue).filter(SimIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="工单不存在")
    return issue_to_out(issue)


@router.post("/{issue_id}/fix", response_model=SimIssueOut)
def register_issue_fix(issue_id: int, payload: SimFixRegister, db: Session = Depends(get_db)):
    """登记修复方案与修复项（fix_items 省略时自动按当前未通过断言补全）。"""
    issue = db.query(SimIssue).filter(SimIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="工单不存在")
    result = register_fix(
        db,
        issue,
        fix_plan=payload.fix_plan,
        fix_owner=payload.fix_owner,
        fix_commit=payload.fix_commit,
        fix_items=payload.fix_items,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    db.refresh(issue)
    return issue_to_out(issue)


@router.post("/{issue_id}/dispatch", response_model=SimIssueOut)
def dispatch_issue_sim(issue_id: int, db: Session = Depends(get_db)):
    """下发仿真回放任务：配置了外部平台则下发并等待回调，否则执行内置规则化回放。"""
    issue = db.query(SimIssue).filter(SimIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="工单不存在")
    if (issue.issue_type or "sim_regression") != "sim_regression":
        raise HTTPException(status_code=400, detail="仅「仿真回归」类工单支持仿真下发；该工单为其它处置类型")
    dispatch_issue(db, issue)
    db.refresh(issue)
    return issue_to_out(issue)


@router.post("/{issue_id}/callback", response_model=SimIssueOut)
def sim_callback(
    issue_id: int,
    payload: Dict[str, Any] = Body(default_factory=dict),
    x_sim_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    """外部仿真平台回调：回写仿真结果与日志，自动推进工单状态。"""
    if SIM_CALLBACK_TOKEN and x_sim_token != SIM_CALLBACK_TOKEN:
        raise HTTPException(status_code=401, detail="回调校验失败：X-Sim-Token 不匹配")
    issue = db.query(SimIssue).filter(SimIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="工单不存在")
    result = apply_callback(db, issue, payload)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    db.refresh(issue)
    return issue_to_out(issue)


@router.patch("/{issue_id}", response_model=SimIssueOut)
def update_issue_status(issue_id: int, status: str, db: Session = Depends(get_db)):
    if status not in ALLOWED_STATUS:
        raise HTTPException(status_code=400, detail=f"status 必须为 {sorted(ALLOWED_STATUS)} 之一")
    issue = db.query(SimIssue).filter(SimIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="工单不存在")
    issue.status = status
    db.commit()
    db.refresh(issue)
    return issue_to_out(issue)


@router.delete("/{issue_id}")
def delete_issue(issue_id: int, db: Session = Depends(get_db)):
    issue = db.query(SimIssue).filter(SimIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="工单不存在")
    db.delete(issue)
    db.commit()
    return {"ok": True, "deleted": issue_id}
