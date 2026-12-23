"""仿真工单核心闭环测试：建单 → 基线回放 → 修复登记 → 复测对比 → 解决，以及多类型工单与状态流转。"""
from conftest import make_takeover

# 同时命中 VRU / 低可见度环境 / 碰撞后果 3 项未通过断言
FAILING_TAKEOVER = make_takeover(
    can_summary={
        "rain_mm_h": 4,
        "visibility_m": 300,
        "ambient_lux": 400,
        "road_mu": 0.9,
        "crash_with": "Pedestrian",
        "injury": "Serious",
    }
)


def _seed(client):
    assert client.post("/api/ingest/takeovers", json=FAILING_TAKEOVER).status_code == 200


def test_issue_create_auto_dispatch_baseline(client):
    _seed(client)
    resp = client.post("/api/sim-issues", json={"trip_id": "TRIP-20261101-01"})
    assert resp.status_code == 200
    issue = resp.json()
    assert issue["issue_type"] == "sim_regression"
    assert issue["sim_status"] == "failed"
    assert issue["status"] == "in_progress"
    checks = {c["name"]: c for c in issue["sim_result"]["checks"]}
    assert len(checks) == 6
    assert checks["场景可复现性"]["status"] == "pass"
    assert checks["提前减速与制动响应"]["status"] == "pass"
    assert checks["弱势交通参与者（VRU）响应"]["status"] == "fail"
    assert checks["低可见度环境适应"]["status"] == "fail"
    assert checks["碰撞后果控制"]["status"] == "fail"
    assert issue["sim_result"]["risk_score"] == 65
    assert issue["baseline_result"]["verdict"] == "failed"
    assert issue["retest_count"] == 0


def test_fix_register_and_retest_loop(client):
    _seed(client)
    issue_id = client.post("/api/sim-issues", json={"trip_id": "TRIP-20261101-01"}).json()["id"]

    # 第一步：只修 VRU → 复测改善 1 项，仍 failed / in_progress
    reg = client.post(
        f"/api/sim-issues/{issue_id}/fix",
        json={"fix_plan": "提升 VRU 召回", "fix_owner": "感知算法组", "fix_commit": "abc1234", "fix_items": ["vru_perception"]},
    )
    assert reg.status_code == 200
    assert reg.json()["status"] == "in_progress"
    assert reg.json()["fix_items"] == ["vru_perception"]

    r1 = client.post(f"/api/sim-issues/{issue_id}/dispatch").json()
    assert r1["sim_status"] == "failed"
    assert r1["retest_count"] == 1
    comp1 = r1["sim_result"]["comparison"]
    assert comp1["improved_count"] == 1
    assert comp1["regressed_count"] == 0
    assert comp1["risk_score_after"] < comp1["risk_score_before"]
    assert r1["status"] == "in_progress"
    assert len(r1["retest_history"]) == 1
    assert r1["retest_history"][0]["round"] == 1

    # 第二步：登记累计修复项后复测 → 全部通过，自动 resolved，待办修复项清空
    reg2 = client.post(
        f"/api/sim-issues/{issue_id}/fix",
        json={"fix_plan": "补齐低可见度补偿与碰撞规避", "fix_owner": "规划算法组", "fix_commit": "def5678",
              "fix_items": ["vru_perception", "sensor_degrade", "low_speed_avoid"]},
    )
    assert reg2.status_code == 200
    r2 = client.post(f"/api/sim-issues/{issue_id}/dispatch").json()
    assert r2["sim_status"] == "passed"
    assert r2["status"] == "resolved"
    assert r2["retest_count"] == 2
    assert r2["fix_items"] == []
    assert len(r2["retest_history"]) == 2
    assert r2["sim_result"]["comparison"]["improved_count"] == 3
    assert r2["sim_result"]["comparison"]["verdict_after"] == "passed"
    assert all(c["status"] == "pass" for c in r2["sim_result"]["checks"])

    # 详情接口与基线保持一致
    detail = client.get(f"/api/sim-issues/{issue_id}").json()
    assert detail["baseline_result"]["risk_score"] == 65
    assert detail["sim_result"]["risk_score"] == 25


def test_fix_items_auto_inferred_and_default_replay(client):
    _seed(client)
    issue_id = client.post("/api/sim-issues", json={"trip_id": "TRIP-20261101-01"}).json()["id"]
    # 不传 fix_items 时按当前未通过断言自动补全
    reg = client.post(f"/api/sim-issues/{issue_id}/fix", json={"fix_plan": "一次性全修"}).json()
    assert sorted(reg["fix_items"]) == ["low_speed_avoid", "sensor_degrade", "vru_perception"]
    done = client.post(f"/api/sim-issues/{issue_id}/dispatch").json()
    assert done["sim_status"] == "passed"
    assert done["status"] == "resolved"


def test_fix_validation_branches(client):
    _seed(client)
    issue_id = client.post("/api/sim-issues", json={"trip_id": "TRIP-20261101-01"}).json()["id"]

    # 非法修复项
    bad_key = client.post(f"/api/sim-issues/{issue_id}/fix", json={"fix_plan": "x", "fix_items": ["nope"]})
    assert bad_key.status_code == 400
    # 空方案被 Pydantic 拦截
    empty_plan = client.post(f"/api/sim-issues/{issue_id}/fix", json={"fix_plan": ""})
    assert empty_plan.status_code == 422
    # 不存在的工单
    assert client.post("/api/sim-issues/99999/fix", json={"fix_plan": "x"}).status_code == 404
    assert client.get("/api/sim-issues/99999").status_code == 404


def test_other_issue_types_and_status_flow(client):
    _seed(client)
    # 非仿真回归类：只建单、不下发仿真，指派对应团队
    resp = client.post("/api/sim-issues", json={"trip_id": "TRIP-20261101-01", "issue_type": "data_collection"})
    assert resp.status_code == 200
    issue = resp.json()
    assert issue["issue_type"] == "data_collection"
    assert issue["assignee"] == "数据采集团队"
    assert issue["sim_status"] == "idle"
    assert issue["status"] == "open"
    issue_id = issue["id"]

    # 非仿真回归类不允许下发仿真
    assert client.post(f"/api/sim-issues/{issue_id}/dispatch").status_code == 400

    # 状态流转与非法状态
    patched = client.patch(f"/api/sim-issues/{issue_id}", params={"status": "closed"})
    assert patched.status_code == 200 and patched.json()["status"] == "closed"
    assert client.patch(f"/api/sim-issues/{issue_id}", params={"status": "bogus"}).status_code == 400

    # 非法类型 / 缺 trip_id
    assert client.post("/api/sim-issues", json={"trip_id": "TRIP-20261101-01", "issue_type": "xxx"}).status_code == 400
    assert client.post("/api/sim-issues", json={}).status_code == 422

    # 列表与删除
    assert len(client.get("/api/sim-issues").json()) == 1
    assert client.delete(f"/api/sim-issues/{issue_id}").status_code == 200
    assert client.get("/api/sim-issues").json() == []
    assert client.delete(f"/api/sim-issues/{issue_id}").status_code == 404


def test_callback_and_missing_trip(client):
    _seed(client)
    # 关联不存在的 trip：回放返回 error，但工单创建成功
    ghost = client.post("/api/sim-issues", json={"trip_id": "TRIP-NOT-EXIST"}).json()
    assert ghost["sim_status"] == "error"
    assert ghost["status"] == "in_progress"

    # 外部平台回调校验与回写
    assert client.post(f"/api/sim-issues/{ghost['id']}/callback", json={"status": "bogus"}).status_code == 400
    callback = client.post(
        f"/api/sim-issues/{ghost['id']}/callback",
        json={"status": "passed", "result": {"verdict": "passed", "risk_score": 10, "checks": []}},
    )
    assert callback.status_code == 200
    assert callback.json()["sim_status"] == "passed"
    assert callback.json()["status"] == "resolved"


def test_create_issue_tool_auto_picks_record(client):
    """未指定 trip_id 时工具自动选风险等级最高、最近的记录。"""
    from app.agent.tools.create_sim_issue import create_sim_issue
    from conftest import make_takeover as mk

    for payload in (
        mk("TRIP-20261101-03", takeover_level="P2", occurred_at="2026-11-01T10:00:00"),
        mk("TRIP-20261101-04", takeover_level="P0", occurred_at="2026-11-01T07:00:00"),
    ):
        assert client.post("/api/ingest/takeovers", json=payload).status_code == 200

    from app.database import SessionLocal

    session = SessionLocal()
    try:
        created = create_sim_issue(session, issue_type="model_training")
        assert created["trip_id"] == "TRIP-20261101-04"
        assert created["issue_type"] == "model_training"
        assert created["assignee"] == "模型训练团队"
        assert created["sim_status"] == "idle"

        err = create_sim_issue(session, issue_type="bad_type")
        assert "error" in err
        err2 = create_sim_issue(session, module="Unknown")
        assert "error" in err2
    finally:
        session.close()
