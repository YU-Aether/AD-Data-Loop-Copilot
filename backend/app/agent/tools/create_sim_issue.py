"""工具 4：create_sim_issue —— 创建结构化数据闭环工单（多处置类型），仿真回归类自动下发仿真回放任务。"""
import json
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ...config import SIM_AUTO_DISPATCH
from ...db.models import RoadtestTakeover, SimIssue
from ...simulation.executor import dispatch_issue

ALLOWED_MODULES = {"Perception", "Planning", "Control"}
ALLOWED_PRIORITIES = {"P0", "P1", "P2", "P3"}

# 工单处置类型目录：不同类型对应不同指派对象与处置动作
ISSUE_TYPES: List[Dict[str, str]] = [
    {
        "key": "sim_regression",
        "label": "仿真回归",
        "prefix": "仿真回归",
        "goal": "在仿真平台回放该场景并验证响应策略",
    },
    {
        "key": "data_collection",
        "label": "数据补采",
        "prefix": "数据补采",
        "goal": "将该场景纳入专项路测采集清单，补充同工况真实数据",
    },
    {
        "key": "spec_revision",
        "label": "规范修订",
        "prefix": "规范修订",
        "goal": "核对现行 ODD / 接管定级规范条款，修订边界定义与降级要求",
    },
    {
        "key": "model_training",
        "label": "模型训练",
        "prefix": "模型训练",
        "goal": "把该场景加入训练样本集，完成标注并纳入下一轮模型训练",
    },
]
ISSUE_TYPE_BY_KEY: Dict[str, Dict[str, str]] = {t["key"]: t for t in ISSUE_TYPES}

MODULE_TEAM = {"Perception": "感知算法组", "Planning": "规划算法组", "Control": "控制算法组"}
DEFAULT_ASSIGNEE = {
    "data_collection": "数据采集团队",
    "spec_revision": "功能安全与规范组",
    "model_training": "模型训练团队",
}

VRU_KEYWORDS = ("pedestrian", "bicyclist", "cyclist", "scooter", "motorcyclist", "non-motorist", "vru")


def _pick_default_takeover(db: Session):
    """未指定 trip_id 时，按风险优先级（P0>P1>P2>P3）+ 最近时间自动挑选一条真实接管记录。"""
    rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    rows = db.query(RoadtestTakeover).all()
    if not rows:
        return None
    rows.sort(key=lambda r: (rank.get(r.takeover_level, 9), -int(r.occurred_at.timestamp()) if r.occurred_at else 0))
    return rows[0]


def _infer_module(takeover: RoadtestTakeover) -> str:
    """按触发原因粗判责任模块：VRU/障碍物识别类优先 Perception，其余默认 Planning。"""
    try:
        can = json.loads(takeover.can_summary_json or "{}")
    except (ValueError, TypeError):
        can = {}
    text = f"{takeover.trigger_reason or ''} {can.get('crash_with') or ''}".lower()
    return "Perception" if any(k in text for k in VRU_KEYWORDS) else "Planning"


def create_sim_issue(
    db: Session,
    trip_id: str = "",
    issue_type: str = "sim_regression",
    assignee: str = "",
    scenario_tags: List[str] = None,
    module: str = "",
    priority: str = "",
    title: str = "",
    description: str = "",
) -> Dict[str, Any]:
    """向 sim_issues 表创建工单，返回工单详情。缺省参数会自动从真实接管记录推导。"""
    trip_id = (trip_id or "").strip()
    issue_type = (issue_type or "sim_regression").strip() or "sim_regression"
    if issue_type not in ISSUE_TYPE_BY_KEY:
        return {"error": f"issue_type 必须为 {sorted(ISSUE_TYPE_BY_KEY)} 之一"}
    type_meta = ISSUE_TYPE_BY_KEY[issue_type]
    takeover = None
    if trip_id:
        takeover = db.query(RoadtestTakeover).filter(RoadtestTakeover.trip_id == trip_id).first()
    else:
        takeover = _pick_default_takeover(db)
        if not takeover:
            return {"error": "库内无接管记录，无法自动选择 trip_id，请显式传入 trip_id"}
        trip_id = takeover.trip_id
    if not priority:
        priority = takeover.takeover_level if takeover and takeover.takeover_level in ALLOWED_PRIORITIES else "P1"
    if not module:
        module = _infer_module(takeover) if takeover else "Planning"
    if module not in ALLOWED_MODULES:
        return {"error": f"module 必须为 {sorted(ALLOWED_MODULES)} 之一"}
    if priority not in ALLOWED_PRIORITIES:
        return {"error": f"priority 必须为 {sorted(ALLOWED_PRIORITIES)} 之一"}
    assignee = (assignee or "").strip() or DEFAULT_ASSIGNEE.get(issue_type, "") or MODULE_TEAM.get(module, module)
    if isinstance(scenario_tags, str):
        scenario_tags = [s.strip() for s in scenario_tags.split(",") if s.strip()]
    scenario_tags = [str(s).strip() for s in (scenario_tags or []) if str(s).strip()]

    if not scenario_tags and takeover:
        scenario_tags = [takeover.scenario_tag]

    if not title:
        tag_text = " + ".join(scenario_tags) if scenario_tags else "接管场景"
        title = f"[{priority}] {tag_text} {type_meta['prefix']} · {trip_id}"
    if not description and takeover:
        try:
            can = json.loads(takeover.can_summary_json or "{}")
        except (ValueError, TypeError):
            can = {}
        if can.get("source") == "NHTSA SGO":
            description = (
                f"NHTSA 事故上报 {trip_id}（{takeover.occurred_at}，{takeover.city}，{takeover.weather}/{takeover.lighting}，"
                f"{takeover.road_type}）与 {can.get('crash_with', '未知对象')} 发生碰撞，"
                f"伤亡：{can.get('injury', '-')}，碰撞前运动：{can.get('sv_pre_crash_movement', '-')}，"
                f"原始车速 {can.get('speed_mph', '-')} mph，Within ODD?={can.get('within_odd', '-')}。"
                f"请 {assignee}（{module} 模块）{type_meta['goal']}。"
            )
        else:
            description = (
                f"路测接管 {trip_id}（{takeover.takeover_level}，{takeover.weather}/{takeover.lighting}，"
                f"{takeover.trigger_reason}，min TTC={takeover.min_ttc_s}s）。"
                f"{takeover.description or ''} 请 {assignee}（{module} 模块）{type_meta['goal']}。"
            )

    issue = SimIssue(
        trip_id=trip_id,
        issue_type=issue_type,
        assignee=assignee,
        scenario_tags=json.dumps(scenario_tags, ensure_ascii=False),
        module=module,
        priority=priority,
        title=title,
        description=description,
        status="open",
    )
    db.add(issue)
    db.commit()
    db.refresh(issue)

    # 仅「仿真回归」类工单自动下发仿真回放任务，结果同步回写工单
    if SIM_AUTO_DISPATCH and issue_type == "sim_regression":
        try:
            dispatch_issue(db, issue)
            db.refresh(issue)
        except Exception as exc:  # noqa: BLE001 下发失败不影响工单本身创建
            issue.sim_status = "error"
            issue.sim_log = f"自动下发失败：{type(exc).__name__}: {exc}"
            db.commit()
            db.refresh(issue)

    try:
        sim_result = json.loads(issue.sim_result_json or "{}")
    except (ValueError, TypeError):
        sim_result = {}

    return {
        "id": issue.id,
        "trip_id": issue.trip_id,
        "issue_type": issue.issue_type,
        "issue_type_label": type_meta["label"],
        "assignee": issue.assignee,
        "scenario_tags": scenario_tags,
        "module": issue.module,
        "priority": issue.priority,
        "title": issue.title,
        "description": issue.description,
        "status": issue.status,
        "sim_status": issue.sim_status or "idle",
        "sim_provider": issue.sim_provider or "",
        "sim_task_id": issue.sim_task_id or "",
        "sim_result": sim_result if isinstance(sim_result, dict) else {},
        "sim_log": issue.sim_log or "",
        "created_at": issue.created_at.isoformat(),
    }
