"""RAG 知识库测试：上传 → 检索（含单分块回归）→ 删除，以及 Embedding/分块单元测试。"""
from app.rag.chunker import chunk_markdown
from app.rag.embeddings import DIM, cosine, embed, tokenize
from app.rag.retriever import _bm25_scores, _normalize

SPEC_MD = """# 城市NOA功能ODD规范

## 2.1 夜间与光照
无路灯夜间场景照度低于 10 lux 时，不在城市 NOA 设计运行域范围内，系统应请求人工接管。

## 2.3 降雨量要求
降雨量超过 8 mm/h 判定为暴雨，系统应退出城市 NOA 功能并提示驾驶员接管。

## 4.2 弱势交通参与者
行人可见距离小于 20 m 且自车车速大于 50 km/h 时，系统应执行减速让行并在 TTC 低于 1.2 s 时触发紧急接管。
"""


def test_upload_search_delete_flow(client):
    resp = client.post(
        "/api/knowledge/upload",
        files={"file": ("odd_spec.md", SPEC_MD.encode("utf-8"), "text/markdown")},
        data={"title": "ODD规范"},
    )
    assert resp.status_code == 200
    doc = resp.json()
    assert doc["chunk_count"] >= 3
    doc_id = doc["id"]

    docs = client.get("/api/knowledge/documents").json()
    assert len(docs) == 1 and docs[0]["title"] == "ODD规范"

    # 命中暴雨条款
    hit = client.post("/api/knowledge/search", json={"query": "暴雨 降雨量 8 mm/h 是否超出 ODD", "top_k": 3}).json()
    assert hit["hit_count"] >= 1
    assert any("8 mm/h" in h["content"] for h in hit["hits"])

    # 删除后分块一起清掉
    assert client.delete(f"/api/knowledge/documents/{doc_id}").status_code == 200
    assert client.get("/api/knowledge/documents").json() == []
    assert client.post("/api/knowledge/search", json={"query": "暴雨", "top_k": 3}).json()["hit_count"] == 0
    assert client.delete("/api/knowledge/documents/99999").status_code == 404


def test_single_chunk_document_is_retrievable(client):
    """回归：仅 1 个分块时 min-max 归一化恒为 0，曾导致永远检索不到。"""
    content = "当降雨量超过 8 mm/h 时判定为暴雨，系统应退出城市 NOA 功能并请求接管。"
    resp = client.post(
        "/api/knowledge/upload",
        files={"file": ("single.txt", content.encode("utf-8"), "text/plain")},
        data={"title": "单块规范"},
    )
    assert resp.status_code == 200
    assert resp.json()["chunk_count"] == 1

    hit = client.post("/api/knowledge/search", json={"query": "暴雨 退出城市 NOA", "top_k": 3}).json()
    assert hit["hit_count"] == 1
    assert hit["hits"][0]["title"] == "单块规范"
    assert hit["hits"][0]["score"] > 0


def test_upload_validation(client):
    # 非法扩展名
    bad_ext = client.post(
        "/api/knowledge/upload",
        files={"file": ("evil.exe", b"abc", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400
    # 空内容
    empty = client.post(
        "/api/knowledge/upload",
        files={"file": ("empty.md", b"   \n", "text/markdown")},
    )
    assert empty.status_code == 400


def test_chunker_splits_by_heading_and_merges_short():
    chunks = chunk_markdown(SPEC_MD)
    clauses = [c["clause"] for c in chunks]
    assert any("2.1" in c for c in clauses)
    assert any("2.3" in c for c in clauses)
    assert all(len(c["content"]) >= 10 for c in chunks)

    short = chunk_markdown("# 标题\n\n短句\n\n## 1.1 条款\n这是一段足够长的条款正文内容，用于验证短块会被合并到前一个分块里。")
    assert len(short) >= 1


def test_embeddings_and_scoring_units():
    v1 = embed("暴雨天气应退出城市 NOA")
    v2 = embed("暴雨天气应退出城市 NOA")
    v3 = embed("晴天高速公路巡航")
    assert v1.shape == (DIM,)
    assert abs(cosine(v1, v2) - 1.0) < 1e-5
    assert cosine(v1, v3) < cosine(v1, v2)
    assert tokenize("TTC 小于 1.2s") == ["ttc", "小", "于", "1", "2s"]

    scores = _bm25_scores(["暴雨"], [["暴雨", "退出"], ["晴天", "巡航"]])
    assert scores[0] > scores[1]
    assert _normalize([1.0]) == [0.0]
    assert _normalize([1.0, 3.0]) == [0.0, 1.0]
    assert _normalize([]) == []
