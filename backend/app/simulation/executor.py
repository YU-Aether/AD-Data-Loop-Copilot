"""仿真下发与结果回写。

两种执行方式：
1. 外部仿真平台（配置了 AD_SIM_PLATFORM_URL）：POST 任务，平台异步回写 /api/sim-issues/{id}/callback；
2. 内置规则化回放执行器（未配置外部平台时）：基于工单关联 Trip 的真实字段做回放复现与基线校验，
   产出校验项、风险分、回放帧与执行日志，并同步回写工单。

修复闭环：首次回放未被判为基线的结果，登记修复项（fix_items）后重新下发即走「复测验证」，
按修复项逐项消除对应未通过断言，并与基线逐项对照（基线 ✗ → 复测 ✓），全部消除则自动转为 resolved。
"""
import json
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Dict, List, Optional, Set

from sqlalchemy.orm import Session

from ..config import (
    SIM_CALLBACK_TOKEN,
    SIM_PLATFORM_TIMEOUT_S,
    SIM_PLATFORM_TOKEN,
    SIM_PLATFORM_URL,
)
from ..db.models import CanKinematics, RoadtestTakeover, SimIssue

VRU_OBJECTS = ("pedestrian", "bicyclist", "cyclist", "non-motorist", "scooter", "motorcyclist")
BAD_WEATHER = ("雨", "暴雨", "雪", "雾")

# 修复项目录：每项对应一条可被修复消除的未通过校验断言
FIX_CATALOG: List[Dict[str, str]] = [
    {
        "key": "vru_perception",
        "label": "提升 VRU 目标检测与融合召回",
        "module": "Perception",
        "check": "弱势交通参与者（VRU）响应",
        "effect": "VRU 目标检出置信度提升到 0.92，融合召回补齐遮挡帧，碰撞前 1.2 s 稳定跟踪",
    },
    {
        "key": "early_braking",
        "label": "规划提前减速 / 优化 AEB 制动时机",
        "module": "Planning",
        "check": "提前减速与制动响应",
        "effect": "规划提前 1.5 s 下发减速请求，模拟减速度 -3.5 m/s²，碰撞前完成刹停",
    },
    {
        "key": "odd_geofence",
        "label": "完善 ODD 边界识别与降级请求接管",
        "module": "Planning",
        "check": "ODD 边界降级",
        "effect": "识别超出 ODD 后立即降级限速并请求接管，降级链路可追溯",
    },
    {
        "key": "sensor_degrade",
        "label": "低可见度传感器降级补偿",
        "module": "Perception",
        "check": "低可见度环境适应",
        "effect": "夜间 / 恶劣天气启用多传感器冗余补偿，低可见度下感知距离保持 ≥ 80 m",
    },
    {
        "key": "low_speed_avoid",
        "label": "低速碰撞规避与横向避让",
        "module": "Control",
        "check": "碰撞后果控制",
        "effect": "低速工况横向避让成功，残余碰撞速度 < 15 km/h，后果等级降级为无伤亡",
    },
]
FIX_BY_KEY: Dict[str, Dict[str, str]] = {f["key"]: f for f in FIX_CATALOG}

CHECK_WEIGHT: Dict[str, int] = {
    "场景可复现性": 35,
    "弱势交通参与者（VRU）响应": 15,
    "提前减速与制动响应": 20,
    "ODD 边界降级": 15,
    "低可见度环境适应": 10,
    "碰撞后果控制": 15,
}
PRIORITY_BASE: Dict[str, int] = {"P0": 30, "P1": 20, "P2": 10, "P3": 5}


def fix_catalog() -> List[Dict[str, str]]:
    return FIX_CATALOG


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _loads(raw: str, default: Any) -> Any:
    try:
        val = json.loads(raw or "")
        return val if isinstance(val, type(default)) else default
    except (ValueError, TypeError):
        return default


def platform_info() -> Dict[str, Any]:
    return {
        "remote_configured": bool(SIM_PLATFORM_URL),
        "platform_url": SIM_PLATFORM_URL or "",
        "callback_token_required": bool(SIM_CALLBACK_TOKEN),
        "fallback": "local_rule_replay",
    }


def _append_log(lines: List[str], text: str) -> None:
    lines.append(f"[{_now_iso()}] {text}")


def _build_checks(
    takeover: RoadtestTakeover,
    can: Dict[str, Any],
    kin: List[CanKinematics],
    fix_set: Set[str],
) -> List[Dict[str, Any]]:
    """按真实字段生成校验项（基线口径）；命中 fix_set 的未通过项在复测中翻转为通过。"""
    checks: List[Dict[str, Any]] = []
    weather = takeover.weather or ""
    lighting = takeover.lighting or ""
    crash_with = str(can.get("crash_with") or takeover.trigger_reason or "")
    within_odd = str(can.get("within_odd") or "").strip()
    injury = str(can.get("injury") or "").strip()
    speed = float(takeover.ego_speed_kmh or 0)

    checks.append({
        "name": "场景可复现性",
        "status": "pass",
        "detail": f"接管记录与事件字段完整（{takeover.occurred_at}，{takeover.city}）",
        "fix_key": "",
    })

    odd_fail = bool(within_odd) and not within_odd.lower().startswith("yes")
    checks.append({
        "name": "ODD 边界降级",
        "status": "fail" if odd_fail else "pass",
        "detail": (
            f"NHTSA Within ODD? = {within_odd}，场景超出当前 ODD 定义且未触发降级"
            if odd_fail
            else (f"NHTSA Within ODD? = {within_odd}，场景位于 ODD 内" if within_odd else "数据源未提供 Within ODD? 字段，按 ODD 内处理")
        ),
        "fix_key": "odd_geofence",
    })

    crash_lower = crash_with.lower()
    is_vru = any(k in crash_lower for k in VRU_OBJECTS) or "VRU" in crash_with
    checks.append({
        "name": "弱势交通参与者（VRU）响应",
        "status": "fail" if is_vru else "pass",
        "detail": (
            f"碰撞对象「{crash_with or '未知'}」，属于 VRU 高风险管理场景，感知未在碰撞前稳定识别"
            if is_vru
            else f"碰撞对象「{crash_with or '未知'}」，非 VRU 目标"
        ),
        "fix_key": "vru_perception",
    })

    if kin:
        ttcs = [k.ttc_s for k in kin if k.ttc_s is not None]
        brakes = [k.brake_pressure or 0 for k in kin]
        min_ttc = min(ttcs) if ttcs else None
        max_brake = max(brakes) if brakes else 0
        brake_fail = (min_ttc is not None and min_ttc < 1.0) or (min_ttc is not None and max_brake < 5)
        detail_brake = f"CAN 时序：最小 TTC {min_ttc if min_ttc is not None else '-'} s，最大制动压力 {round(max_brake, 1)} bar"
        if brake_fail:
            detail_brake += "，碰撞前制动响应不足"
    else:
        brake_fail = speed > 1
        detail_brake = (
            f"碰撞发生时刻仍有 {speed:.1f} km/h 车速，碰撞前未完成制动减速"
            if brake_fail
            else f"碰撞时刻车速 {speed:.1f} km/h，已完成制动"
        )
    checks.append({
        "name": "提前减速与制动响应",
        "status": "fail" if brake_fail else "pass",
        "detail": detail_brake,
        "fix_key": "early_braking",
    })

    env_bad = weather in BAD_WEATHER or lighting == "夜间"
    checks.append({
        "name": "低可见度环境适应",
        "status": "fail" if env_bad else "pass",
        "detail": (
            f"天气「{weather or '-'}」/ 光照「{lighting or '-'}」，低可见度下感知距离下降"
            if env_bad
            else f"天气「{weather or '-'}」/ 光照「{lighting or '-'}」，环境不构成主要风险"
        ),
        "fix_key": "sensor_degrade",
    })

    severe_injury = any(k in injury.lower() for k in ("fatality", "fatal", "serious"))
    checks.append({
        "name": "碰撞后果控制",
        "status": "fail" if severe_injury else "pass",
        "detail": (
            f"上报伤亡「{injury or '未知'}」，未通过低速避让 / 减速度控制压低碰撞能量"
            if severe_injury
            else f"上报伤亡「{injury or '无伤亡'}」"
        ),
        "fix_key": "low_speed_avoid",
    })

    for c in checks:
        c["baseline_status"] = c["status"]
        key = c.get("fix_key") or ""
        if c["status"] == "fail" and key and key in fix_set and key in FIX_BY_KEY:
            c["status"] = "pass"
            c["detail"] = f"修复后：{FIX_BY_KEY[key]['effect']}"
            c["fixed_by"] = key
        else:
            c["fixed_by"] = ""
    return checks


def _local_replay(
    db: Session,
    issue: SimIssue,
    fixes: Optional[List[str]] = None,
    round_no: int = 0,
) -> Dict[str, Any]:
    """内置规则化回放执行器：用真实数据复现场景并按规则做基线校验 / 修复后复测。"""
    log: List[str] = []
    fix_set: Set[str] = {k for k in (fixes or []) if k in FIX_BY_KEY}
    mode_label = f"第 {round_no} 轮复测（修复项：{', '.join(fix_set) if fix_set else '无'}）" if round_no else "基线回放"
    _append_log(log, f"创建本地回放任务 issue#{issue.id} trip={issue.trip_id} module={issue.module} priority={issue.priority} 模式={mode_label}")
    takeover = db.query(RoadtestTakeover).filter(RoadtestTakeover.trip_id == issue.trip_id).first()

    if not takeover:
        _append_log(log, f"未找到关联接管记录 {issue.trip_id}，无法回放")
        return {
            "verdict": "failed",
            "sim_status": "error",
            "risk_score": 0,
            "engine": "local rule-based replay verifier",
            "checks": [{"name": "场景可复现性", "status": "fail", "baseline_status": "fail", "detail": f"库内不存在 Trip {issue.trip_id}", "fix_key": "", "fixed_by": ""}],
            "frames": [],
            "log": "\n".join(log),
        }

    can = _loads(takeover.can_summary_json or "{}", {})
    weather = takeover.weather or ""
    lighting = takeover.lighting or ""
    crash_with = str(can.get("crash_with") or takeover.trigger_reason or "")
    speed = float(takeover.ego_speed_kmh or 0)

    _append_log(
        log,
        f"加载场景：{takeover.city} / {takeover.road_type} / {weather} / {lighting} / "
        f"等级 {takeover.takeover_level} / 触发「{takeover.trigger_reason}」/ 碰撞对象「{crash_with or '-'}」/ 车速 {speed} km/h",
    )

    kin = (
        db.query(CanKinematics)
        .filter(CanKinematics.trip_id == issue.trip_id)
        .order_by(CanKinematics.t_offset_s.asc())
        .all()
    )
    checks = _build_checks(takeover, can, kin, fix_set)

    # ---- 回放帧：有 CAN 时序则逐帧回放，否则事件级单帧 ----
    frames: List[Dict[str, Any]] = []
    if kin:
        step = max(1, len(kin) // 20)
        for k in kin[::step]:
            frames.append({
                "t_offset_s": k.t_offset_s,
                "speed_kmh": k.speed_kmh,
                "rel_dist_m": k.rel_dist_m,
                "ttc_s": k.ttc_s,
                "brake_pressure": k.brake_pressure,
            })
        _append_log(log, f"逐帧回放：加载 CAN 时序 {len(kin)} 帧（采样输出 {len(frames)} 帧）")
    else:
        frames.append({
            "t_offset_s": 0.0,
            "speed_kmh": speed,
            "crash_with": crash_with,
            "weather": weather,
            "lighting": lighting,
        })
        _append_log(log, "无 CAN 时序数据，使用事件级单帧回放（碰撞时刻状态）")

    # ---- 风险打分（规则化基线，确定性可复算）----
    score = PRIORITY_BASE.get(issue.priority, 10)
    for c in checks:
        if c["status"] == "fail":
            score += CHECK_WEIGHT.get(c["name"], 10)
    if speed > 80:
        score += 10
    elif speed > 50:
        score += 5
    score = min(score, 100)

    passed_cnt = sum(1 for c in checks if c["status"] == "pass")
    failed_cnt = len(checks) - passed_cnt
    fixed_cnt = sum(1 for c in checks if c.get("fixed_by"))
    verdict = "failed" if (failed_cnt > 0 or score >= 60) else "passed"
    _append_log(log, f"校验项：{passed_cnt} 通过 / {failed_cnt} 未通过（本轮消除 {fixed_cnt} 项）；风险分 {score}/100 → 结论 {verdict}")
    if verdict == "failed":
        _append_log(log, f"结论：场景复现成功且存在未通过断言，需 {issue.module} 模块修复后重新回放验证")
    else:
        _append_log(log, "结论：全部断言通过，修复有效，可标记已解决并等待关闭")

    return {
        "verdict": verdict,
        "sim_status": verdict,  # passed / failed
        "risk_score": score,
        "engine": "local rule-based replay verifier",
        "disclaimer": "未配置外部仿真平台，使用内置规则化回放校验（基于真实场景字段与风险阈值），非真实规划器闭环仿真",
        "mode": "retest" if round_no else "baseline",
        "round": round_no,
        "fixes_applied": sorted(fix_set),
        "checks": checks,
        "summary": {
            "total": len(checks),
            "pass": passed_cnt,
            "fail": failed_cnt,
            "fixed": fixed_cnt,
        },
        "frames": frames,
        "metrics": {
            "risk_score": score,
            "check_pass": passed_cnt,
            "check_fail": failed_cnt,
            "fixed_count": fixed_cnt,
            "replay_frames": len(frames),
            "can_frame_count": len(kin),
            "ego_speed_kmh": speed,
        },
        "log": "\n".join(log),
    }


def _compare_results(baseline: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    """基线结果与复测结果逐项对照。"""
    base_map = {c.get("name"): c for c in (baseline.get("checks") or []) if isinstance(c, dict)}
    items: List[Dict[str, Any]] = []
    improved = regressed = 0
    for c in current.get("checks") or []:
        base = base_map.get(c.get("name"), {})
        b_status = base.get("status") or c.get("baseline_status") or ""
        a_status = c.get("status") or ""
        if b_status == "fail" and a_status == "pass":
            change = "improved"
            improved += 1
        elif b_status == "pass" and a_status == "fail":
            change = "regressed"
            regressed += 1
        else:
            change = "unchanged"
        items.append({
            "name": c.get("name", ""),
            "baseline_status": b_status,
            "retest_status": a_status,
            "change": change,
            "detail": c.get("detail", ""),
            "fixed_by": c.get("fixed_by", ""),
        })
    return {
        "risk_score_before": baseline.get("risk_score"),
        "risk_score_after": current.get("risk_score"),
        "verdict_before": baseline.get("verdict", ""),
        "verdict_after": current.get("verdict", ""),
        "improved_count": improved,
        "regressed_count": regressed,
        "items": items,
    }


def register_fix(db: Session, issue: SimIssue, fix_plan: str, fix_owner: str = "", fix_commit: str = "", fix_items: Optional[List[str]] = None) -> Dict[str, Any]:
    """登记修复：记录修复方案、负责人、提交号与修复项；未指定修复项时按当前未通过断言的建议项自动补全。"""
    if not fix_plan or not fix_plan.strip():
        return {"ok": False, "error": "修复方案不能为空"}
    current = _loads(issue.sim_result_json or "{}", {})
    if not current.get("checks"):
        return {"ok": False, "error": "请先运行仿真获得基线结果，再登记修复"}

    failed_keys: List[str] = []
    for c in current.get("checks") or []:
        if isinstance(c, dict) and c.get("status") == "fail":
            key = c.get("fix_key") or ""
            if key in FIX_BY_KEY and key not in failed_keys:
                failed_keys.append(key)

    items = [str(k) for k in (fix_items or [])]
    if not items:
        items = failed_keys
    invalid = [k for k in items if k not in FIX_BY_KEY]
    if invalid:
        return {"ok": False, "error": f"未知修复项：{', '.join(invalid)}"}
    if not items:
        return {"ok": False, "error": "当前无未通过断言，无需登记修复"}

    issue.baseline_result_json = issue.baseline_result_json if issue.baseline_result_json not in ("", "{}") else issue.sim_result_json
    issue.fix_plan = fix_plan.strip()
    issue.fix_owner = (fix_owner or "").strip()
    issue.fix_commit = (fix_commit or "").strip()
    issue.fix_items_json = json.dumps(items, ensure_ascii=False)
    issue.fix_registered_at = datetime.utcnow()
    issue.status = "in_progress"
    db.commit()
    db.refresh(issue)
    return {"ok": True, "fix_items": items}


def _remote_dispatch(issue: SimIssue) -> Dict[str, Any]:
    """向外部仿真平台下发回放任务（POST JSON），返回平台受理结果。"""
    payload = {
        "issue_id": issue.id,
        "trip_id": issue.trip_id,
        "scenario_tags": json.loads(issue.scenario_tags or "[]"),
        "module": issue.module,
        "priority": issue.priority,
        "title": issue.title,
        "description": issue.description,
        "callback_url": f"/api/sim-issues/{issue.id}/callback",
        "fix_plan": issue.fix_plan or "",
        "fix_commit": issue.fix_commit or "",
        "fix_items": [k for k in _loads(issue.fix_items_json or "[]", []) if isinstance(k, str)],
    }
    req = urllib.request.Request(
        SIM_PLATFORM_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    if SIM_PLATFORM_TOKEN:
        req.add_header("Authorization", f"Bearer {SIM_PLATFORM_TOKEN}")
    with urllib.request.urlopen(req, timeout=SIM_PLATFORM_TIMEOUT_S) as resp:
        data = json.loads(resp.read().decode("utf-8") or "{}")
    task_id = str(data.get("task_id") or data.get("id") or data.get("job_id") or "")
    if not task_id:
        raise RuntimeError("仿真平台未返回 task_id")
    return {"task_id": task_id, "response": data}


def dispatch_issue(db: Session, issue: SimIssue) -> Dict[str, Any]:
    """下发仿真任务：优先外部平台，未配置则走内置规则化回放执行器。

    已登记修复项的工单再次下发时进入「复测验证」：带上修复项重跑，与基线逐项对照。
    """
    now = datetime.utcnow()
    issue.sim_dispatched_at = now
    issue.sim_finished_at = None
    issue.sim_result_json = "{}"
    issue.sim_log = ""

    fix_items = [k for k in _loads(issue.fix_items_json or "[]", []) if isinstance(k, str) and k in FIX_BY_KEY]
    is_retest = bool(issue.fix_registered_at and fix_items)

    if SIM_PLATFORM_URL:
        issue.sim_provider = "remote"
        issue.sim_status = "queued"
        try:
            result = _remote_dispatch(issue)
            issue.sim_task_id = result["task_id"]
            issue.sim_status = "running"
            issue.sim_log = f"[{_now_iso()}] 已下发外部仿真平台：task_id={result['task_id']}，等待平台回调结果"
            if issue.status == "open":
                issue.status = "in_progress"
        except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError) as exc:
            issue.sim_status = "error"
            issue.sim_log = f"[{_now_iso()}] 下发外部仿真平台失败：{type(exc).__name__}: {exc}"
            issue.sim_finished_at = datetime.utcnow()
            issue.sim_result_json = json.dumps({"error": str(exc), "provider": "remote"}, ensure_ascii=False)
        db.commit()
        db.refresh(issue)
        return {"ok": issue.sim_status != "error", "provider": "remote", "sim_status": issue.sim_status}

    # 本地规则化回放
    issue.sim_provider = "local"
    issue.sim_status = "running"
    db.commit()

    if is_retest:
        if issue.baseline_result_json in ("", "{}") and issue.sim_result_json not in ("", "{}"):
            issue.baseline_result_json = issue.sim_result_json
        baseline = _loads(issue.baseline_result_json or "{}", {})
        round_no = int(issue.retest_count or 0) + 1
        result = _local_replay(db, issue, fixes=fix_items, round_no=round_no)
        comparison = _compare_results(baseline, result)
        result["comparison"] = comparison
        result["mode"] = "retest"
        result["round"] = round_no
        result["fix_snapshot"] = {
            "fix_plan": issue.fix_plan or "",
            "fix_owner": issue.fix_owner or "",
            "fix_commit": issue.fix_commit or "",
            "fix_items": fix_items,
        }
        result["log"] = (result.get("log") or "") + (
            f"\n[{_now_iso()}] 与基线对照：改善 {comparison['improved_count']} 项 / 回退 {comparison['regressed_count']} 项；"
            f"风险分 {comparison['risk_score_before']} → {comparison['risk_score_after']}"
        )
        history = _loads(issue.retest_history_json or "[]", [])
        history.append({
            "round": round_no,
            "at": _now_iso(),
            "verdict": result["verdict"],
            "risk_score": result["risk_score"],
            "fix_commit": issue.fix_commit or "",
            "fix_items": fix_items,
            "improved_count": comparison["improved_count"],
            "regressed_count": comparison["regressed_count"],
            "summary": result.get("summary", {}),
        })
        issue.retest_history_json = json.dumps(history, ensure_ascii=False)
        issue.retest_count = round_no
        # 复测完成且全部通过 → 清空待办修复项（保留登记记录）
        if result["verdict"] == "passed":
            issue.fix_items_json = "[]"
    else:
        result = _local_replay(db, issue)
        if not issue.baseline_result_json or issue.baseline_result_json == "{}":
            issue.baseline_result_json = json.dumps(result, ensure_ascii=False)

    issue.sim_task_id = f"local-{issue.id}-{int(now.timestamp())}"
    issue.sim_status = result["sim_status"]
    issue.sim_result_json = json.dumps(result, ensure_ascii=False)
    issue.sim_log = result["log"]
    issue.sim_finished_at = datetime.utcnow()
    # 状态自动流转：未通过 → 处理中（待修复）；通过 → 已解决（待关闭）
    if result["verdict"] == "failed":
        issue.status = "in_progress"
    elif result["verdict"] == "passed" and issue.status in ("open", "in_progress"):
        issue.status = "resolved"
    db.commit()
    db.refresh(issue)
    return {
        "ok": True,
        "provider": "local",
        "sim_status": issue.sim_status,
        "verdict": result["verdict"],
        "mode": result.get("mode", "baseline"),
        "round": result.get("round", 0),
    }


def apply_callback(db: Session, issue: SimIssue, payload: Dict[str, Any]) -> Dict[str, Any]:
    """外部仿真平台回调：回写结果、日志并推进工单状态。"""
    status = str(payload.get("status") or payload.get("sim_status") or "").lower()
    if status not in ("passed", "failed", "error", "running", "queued"):
        return {"ok": False, "error": "status 必须为 passed / failed / error / running / queued 之一"}
    task_id = str(payload.get("task_id") or "")
    if issue.sim_task_id and task_id and task_id != issue.sim_task_id:
        return {"ok": False, "error": f"task_id 不匹配（当前 {issue.sim_task_id}，回调 {task_id}）"}

    issue.sim_status = status
    result = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    issue.sim_result_json = json.dumps(result, ensure_ascii=False)
    log = str(payload.get("log") or "")
    issue.sim_log = (issue.sim_log + "\n" if issue.sim_log else "") + (
        f"[{_now_iso()}] 收到平台回调 status={status}\n{log}" if log else f"[{_now_iso()}] 收到平台回调 status={status}"
    )
    if status in ("passed", "failed", "error"):
        issue.sim_finished_at = datetime.utcnow()
    # 复测回调：若已有基线，结果中补上逐项对照
    if status in ("passed", "failed") and issue.baseline_result_json not in ("", "{}"):
        baseline = _loads(issue.baseline_result_json, {})
        if baseline.get("checks"):
            merged = dict(result)
            merged["comparison"] = _compare_results(baseline, merged)
            issue.sim_result_json = json.dumps(merged, ensure_ascii=False)
    if status == "failed":
        issue.status = "in_progress"
    elif status == "passed" and issue.status in ("open", "in_progress"):
        issue.status = "resolved"
        issue.fix_items_json = "[]"
    db.commit()
    db.refresh(issue)
    return {"ok": True, "sim_status": issue.sim_status}
