"""SSE 对话引擎测试：Mock 引擎真实查库、ODD 判定、建单事件、会话与 Trace 落库、级联删除。"""
from conftest import make_takeover, parse_sse

IN_ODD_TAKEOVER = make_takeover(
    trip_id="TRIP-20261101-10",
    weather="晴",
    lighting="白天",
    can_summary={"rain_mm_h": 2, "visibility_m": 300, "ambient_lux": 400, "road_mu": 0.9, "crash_with": "Pedestrian"},
)
OUT_ODD_TAKEOVER = make_takeover(
    trip_id="TRIP-20261101-11",
    weather="暴雨",
    can_summary={"rain_mm_h": 12, "visibility_m": 80, "ambient_lux": 300, "road_mu": 0.8},
)


def _chat(client, message, session_id=None):
    payload = {"message": message, "config": {"demo_mode": True, "api_key": "", "model": "demo-mock"}}
    if session_id:
        payload["session_id"] = session_id
    resp = client.post("/api/chat/stream", json=payload)
    assert resp.status_code == 200
    return parse_sse(resp.text)


def test_chat_odd_issue_full_loop(client):
    client.post("/api/ingest/takeovers", json=IN_ODD_TAKEOVER)
    events = _chat(client, "对照 ODD 规范判断 TRIP-20261101-10 是否超出设计运行域，若未超出，请为规划模块创建一条仿真回归工单")
    names = [e for e, _ in events]

    assert names[0] == "meta"
    assert events[0][1]["mode"] == "mock"
    tools = [d["tool"] for e, d in events if e == "tool_call"]
    assert tools == ["roadtest_telemetry_sql", "adas_spec_rag", "create_sim_issue"]
    assert "thought" in names and "token" in names and "rag_hit" in names
    created = [d for e, d in events if e == "sim_issue_created"]
    assert len(created) == 1
    assert created[0]["issue"]["trip_id"] == "TRIP-20261101-10"
    assert created[0]["issue"]["sim_status"] == "failed"

    done = [d for e, d in events if e == "done"][-1]
    assert done["steps"] >= 3
    assert done["tool_calls"] == 3
    assert done["tokens"]["total"] > 0
    assert isinstance(done["elapsed_ms"], int)
    assert done["finish_reason"] == "stop"

    # 落库：会话 + 两条消息 + Trace 事件流
    sessions = client.get("/api/sessions").json()
    assert len(sessions) == 1
    detail = client.get(f"/api/sessions/{sessions[0]['id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    trace = client.get(f"/api/traces/{done['trace_id']}").json()
    assert trace["mode"] == "mock" and trace["tool_calls"] == 3
    assert any(ev["event"] == "tool_call" for ev in trace["events"])
    assert len(client.get("/api/traces", params={"session_id": sessions[0]["id"]}).json()) == 1


def test_chat_ood_out_does_not_create_issue(client):
    client.post("/api/ingest/takeovers", json=OUT_ODD_TAKEOVER)
    events = _chat(client, "对照 ODD 规范判断 TRIP-20261101-11 是否超出设计运行域，并创建仿真回归工单")
    names = [e for e, _ in events]
    assert "sim_issue_created" not in names
    tools = [d["tool"] for e, d in events if e == "tool_call"]
    assert tools == ["roadtest_telemetry_sql", "adas_spec_rag"]
    answer = "".join(d["delta"] for e, d in events if e == "token")
    assert "超出 ODD" in answer
    assert client.get("/api/sim-issues").json() == []


def test_chat_create_non_sim_issue_by_keyword(client):
    client.post("/api/ingest/takeovers", json=IN_ODD_TAKEOVER)
    events = _chat(client, "为 TRIP-20261101-10 创建一条数据补采工单")
    created = [d for e, d in events if e == "sim_issue_created"]
    assert len(created) == 1
    assert created[0]["issue"]["issue_type"] == "data_collection"
    assert created[0]["issue"]["sim_status"] == "idle"


def test_chat_trip_detail_chart_and_top(client):
    client.post("/api/ingest/takeovers", json=IN_ODD_TAKEOVER)
    detail_events = _chat(client, "查出 TRIP-20261101-10 的详情，并画出接管前后 10 秒车速与 TTC 变化曲线")
    charts = [d for e, d in detail_events if e == "chart"]
    assert len(charts) == 1
    assert charts[0]["trip_id"] == "TRIP-20261101-10"
    assert len(charts[0]["series"]["time_s"]) == 5

    top_events = _chat(client, "统计近期接管率最高的 Top 3 场景")
    tools = [d["tool"] for e, d in top_events if e == "tool_call"]
    assert tools == ["roadtest_telemetry_sql", "roadtest_telemetry_sql"]
    answer = "".join(d["delta"] for e, d in top_events if e == "token")
    assert "Top 3" in answer


def test_chat_smalltalk_and_rag_only(client):
    events = _chat(client, "你好")
    assert not [d for e, d in events if e == "tool_call"]
    answer = "".join(d["delta"] for e, d in events if e == "token")
    assert "AD Data-Loop Copilot" in answer

    rag_events = _chat(client, "接管定级标准里 P0/P1 是如何划分的？")
    tools = [d["tool"] for e, d in rag_events if e == "tool_call"]
    assert tools == ["adas_spec_rag"]


def test_session_rename_and_cascade_delete(client):
    client.post("/api/ingest/takeovers", json=IN_ODD_TAKEOVER)
    events = _chat(client, "统计近期接管率最高的 Top 3 场景")
    trace_id = [d for e, d in events if e == "done"][-1]["trace_id"]
    session_id = [d for e, d in events if e == "meta"][0]["session_id"]

    renamed = client.patch(f"/api/sessions/{session_id}", params={"title": "Top3 场景统计"})
    assert renamed.status_code == 200 and renamed.json()["title"] == "Top3 场景统计"

    # 删除会话应级联清理消息与 Trace
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    assert client.get(f"/api/sessions/{session_id}").status_code == 404
    assert client.get(f"/api/traces/{trace_id}").status_code == 404
    assert client.get("/api/traces").json() == []
    assert client.delete(f"/api/sessions/{session_id}").status_code == 404
    assert client.get("/api/traces/not-exist").status_code == 404


def test_same_session_continues_history(client):
    client.post("/api/ingest/takeovers", json=IN_ODD_TAKEOVER)
    first = _chat(client, "统计近期接管率最高的 Top 3 场景")
    session_id = [d for e, d in first if e == "meta"][0]["session_id"]
    _chat(client, "你好", session_id=session_id)
    detail = client.get(f"/api/sessions/{session_id}").json()
    assert len(detail["messages"]) == 4
    assert len(client.get("/api/traces", params={"session_id": session_id}).json()) == 2


def test_chat_validation(client):
    assert client.post("/api/chat/stream", json={"message": ""}).status_code == 422
    assert client.post("/api/chat/stream", json={}).status_code == 422
