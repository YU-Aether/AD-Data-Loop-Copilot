"""执行器单元测试：check 判定、结果对照、回调合并、分块逻辑。"""
import json

from app.db.models import SimIssue
from app.simulation.executor import (
    CHECK_WEIGHT,
    FIX_CATALOG,
    _compare_results,
    apply_callback,
    platform_info,
    register_fix,
)


def test_weights_and_catalog_consistency():
    # 每项修复对应一个真实存在的校验项
    weight_names = set(CHECK_WEIGHT)
    for item in FIX_CATALOG:
        assert item["check"] in weight_names
    assert sum(CHECK_WEIGHT.values()) == 110  # 场景可复现性不计入风险扣分也可独立存在


def test_compare_results_counts_improved_regressed_unchanged():
    baseline = {
        "risk_score": 70,
        "verdict": "failed",
        "checks": [
            {"name": "A", "status": "fail", "detail": "base"},
            {"name": "B", "status": "pass", "detail": "base"},
            {"name": "C", "status": "fail", "detail": "base"},
        ],
    }
    current = {
        "risk_score": 45,
        "verdict": "failed",
        "checks": [
            {"name": "A", "status": "pass", "detail": "fixed", "fixed_by": "vru_perception"},
            {"name": "B", "status": "fail", "detail": "regressed"},
            {"name": "C", "status": "fail", "detail": "still"},
        ],
    }
    comp = _compare_results(baseline, current)
    assert comp["improved_count"] == 1
    assert comp["regressed_count"] == 1
    assert comp["risk_score_before"] == 70
    assert comp["risk_score_after"] == 45
    changes = {i["name"]: i["change"] for i in comp["items"]}
    assert changes == {"A": "improved", "B": "regressed", "C": "unchanged"}
    assert comp["items"][0]["fixed_by"] == "vru_perception"


def test_register_fix_requires_baseline_and_known_items(db):
    issue = SimIssue(trip_id="T-1", module="Planning", priority="P1", title="t", status="open")
    db.add(issue)
    db.commit()

    # 无回放结果不能登记修复
    res = register_fix(db, issue, fix_plan="先修一下")
    assert res["ok"] is False and "基线" in res["error"]

    # 有结果后正常登记
    issue.sim_result_json = json.dumps({
        "checks": [{"name": "弱势交通参与者（VRU）响应", "status": "fail", "fix_key": "vru_perception"}]
    })
    db.commit()
    ok = register_fix(db, issue, fix_plan="提升召回", fix_owner="感知", fix_commit="c1")
    assert ok["ok"] is True and ok["fix_items"] == ["vru_perception"]
    assert issue.status == "in_progress"
    assert issue.baseline_result_json != "{}"

    # 修复项非法
    bad = register_fix(db, issue, fix_plan="x", fix_items=["unknown_key"])
    assert bad["ok"] is False


def test_apply_callback_merges_comparison(db):
    issue = SimIssue(
        trip_id="T-2", module="Planning", priority="P1", title="t", status="in_progress",
        sim_status="running", sim_task_id="task-1",
        baseline_result_json=json.dumps({
            "risk_score": 60,
            "verdict": "failed",
            "checks": [{"name": "提前减速与制动响应", "status": "fail", "detail": "旧"}],
        }),
    )
    db.add(issue)
    db.commit()

    # task_id 不匹配
    mismatch = apply_callback(db, issue, {"status": "passed", "task_id": "other"})
    assert mismatch["ok"] is False

    ok = apply_callback(db, issue, {
        "status": "passed",
        "task_id": "task-1",
        "log": "复测通过",
        "result": {
            "verdict": "passed",
            "risk_score": 20,
            "checks": [{"name": "提前减速与制动响应", "status": "pass", "detail": "已修复"}],
        },
    })
    assert ok["ok"] is True
    assert issue.sim_status == "passed"
    assert issue.status == "resolved"
    assert issue.fix_items_json == "[]"
    merged = json.loads(issue.sim_result_json)
    assert merged["comparison"]["improved_count"] == 1
    assert merged["comparison"]["risk_score_before"] == 60
    assert merged["comparison"]["risk_score_after"] == 20
    assert "复测通过" in issue.sim_log


def test_platform_info_default_local():
    info = platform_info()
    assert info["remote_configured"] is False
    assert info["fallback"] == "local_rule_replay"
