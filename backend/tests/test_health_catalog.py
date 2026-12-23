"""基础接口与目录类测试：健康检查、工单类型目录、仿真平台状态。"""
from app.simulation.executor import FIX_CATALOG


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "ad-dataloop-copilot"
    assert body["max_steps"] == 6


def test_root(client):
    body = client.get("/").json()
    assert body["service"] == "ad-dataloop-copilot"
    assert body["health"] == "/api/health"


def test_issue_types_catalog(client):
    resp = client.get("/api/sim-issues/types")
    assert resp.status_code == 200
    keys = [t["key"] for t in resp.json()["types"]]
    assert keys == ["sim_regression", "data_collection", "spec_revision", "model_training"]


def test_sim_platform_status_includes_catalog(client):
    body = client.get("/api/sim-issues/platform/status").json()
    assert body["remote_configured"] is False
    assert body["fallback"] == "local_rule_replay"
    assert len(body["fix_catalog"]) == len(FIX_CATALOG) == 5
    assert "issue_types" in body and len(body["issue_types"]) == 4


def test_ingest_status_defaults(client):
    body = client.get("/api/ingest/status").json()
    assert body["remote_api_configured"] is False
    assert "ADS" in body["nhtsa_urls"] and "ADAS" in body["nhtsa_urls"]
