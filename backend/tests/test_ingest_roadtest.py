"""数据接入与查询测试：Webhook 推送、CSV 导入、筛选、CAN 时序、错误分支。"""
from conftest import make_takeover


def test_ingest_push_and_query(client):
    resp = client.post("/api/ingest/takeovers", json=make_takeover())
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["created"] == 1
    assert body["kinematics_points"] == 5

    # 列表 + 筛选
    rows = client.get("/api/roadtest/takeovers", params={"weather": "雨", "level": "P1"}).json()
    assert len(rows) == 1
    assert rows[0]["trip_id"] == "TRIP-20261101-01"
    assert rows[0]["can_summary"]["rain_mm_h"] == 12
    assert client.get("/api/roadtest/takeovers", params={"weather": "晴"}).json() == []

    # 详情与 404
    detail = client.get("/api/roadtest/takeovers/TRIP-20261101-01")
    assert detail.status_code == 200
    assert detail.json()["trigger_reason"] == "行人横穿"
    assert client.get("/api/roadtest/takeovers/TRIP-00000000-00").status_code == 404

    # CAN 时序
    kin = client.get("/api/roadtest/kinematics/TRIP-20261101-01").json()
    assert kin["series"]["time_s"] == [-2.0, -1.0, 0.0, 1.0, 2.0]
    assert kin["series"]["speed_kmh"][0] == 55.0
    assert kin["series"]["ttc_s"][3] is None
    assert client.get("/api/roadtest/kinematics/NOPE").status_code == 404


def test_ingest_partial_and_invalid(client):
    # 缺 occurred_at 的记录被跳过但整体 200
    resp = client.post("/api/ingest/takeovers", json=[make_takeover(), {"trip_id": "BAD-1"}])
    assert resp.status_code == 200
    body = resp.json()
    assert body["created"] == 1
    assert body["skipped"] == 1

    # 包裹结构 data.items 也能识别
    wrapped = {"data": {"items": [make_takeover("TRIP-20261101-02")]}}
    assert client.post("/api/ingest/takeovers", json=wrapped).json()["created"] == 1

    # 重复 trip_id 走更新而不是新增
    again = client.post("/api/ingest/takeovers", json=make_takeover(ego_speed_kmh=70))
    assert again.json()["updated"] == 1
    assert client.get("/api/roadtest/takeovers/TRIP-20261101-01").json()["ego_speed_kmh"] == 70.0

    # 非法 JSON / 无法识别结构
    bad = client.post("/api/ingest/takeovers", content=b"{not-json", headers={"Content-Type": "application/json"})
    assert bad.status_code in (400, 422)
    assert client.post("/api/ingest/takeovers", json={"foo": "bar"}).status_code == 400


def test_ingest_upload_csv(client):
    csv_text = (
        "trip_id,occurred_at,takeover_level,trigger_reason,city,weather,lighting,road_type,ego_speed_kmh,min_ttc_s,duration_s\n"
        "TRIP-20261102-01,2026-11-02 09:00:00,P0,行人横穿,北京,晴,白天,城市道路,45,1.1,5\n"
    )
    resp = client.post(
        "/api/ingest/takeovers/upload",
        files={"file": ("takeovers.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 200
    assert resp.json()["created"] == 1
    assert client.get("/api/roadtest/takeovers/TRIP-20261102-01").json()["takeover_level"] == "P0"

    # 非法扩展名
    bad = client.post("/api/ingest/takeovers/upload", files={"file": ("x.xlsx", b"a,b", "application/octet-stream")})
    assert bad.status_code == 400


def test_sync_error_branches(client):
    assert client.post("/api/ingest/sync").status_code == 400
    assert client.post("/api/ingest/sync/nhtsa", params={"source": "FOO"}).status_code == 400
