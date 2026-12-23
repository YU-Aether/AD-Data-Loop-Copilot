"""混合检索：本地向量余弦相似度 + BM25 关键词打分。"""
import math
from collections import Counter
from typing import Dict, List, Optional

import numpy as np
from sqlalchemy.orm import Session

from ..config import RAG_MIN_SCORE, RAG_TOP_K
from ..db.models import Document, DocumentChunk
from .embeddings import cosine, embed, json_to_vector, tokenize, vector_to_json

K1 = 1.5
B = 0.75


def index_document(db: Session, doc: Document, chunks: List[Dict[str, str]]) -> None:
    """将分块写入 document_chunks 并持久化向量。"""
    for idx, chunk in enumerate(chunks):
        vec = embed(f"{chunk.get('clause', '')} {chunk['content']}")
        db.add(DocumentChunk(
            document_id=doc.id,
            chunk_index=idx,
            clause=chunk.get("clause", "") or f"第{idx + 1}节",
            content=chunk["content"],
            embedding_json=vector_to_json(vec),
        ))


def _bm25_scores(query_tokens: List[str], docs_tokens: List[List[str]]) -> List[float]:
    """计算查询对各文档的 BM25 分数。"""
    n_docs = len(docs_tokens)
    if n_docs == 0:
        return []
    avgdl = sum(len(d) for d in docs_tokens) / n_docs or 1.0
    df: Counter = Counter()
    for tokens in docs_tokens:
        for t in set(tokens):
            df[t] += 1
    scores: List[float] = []
    for tokens in docs_tokens:
        tf = Counter(tokens)
        dl = len(tokens)
        score = 0.0
        for q in query_tokens:
            if q not in tf:
                continue
            idf = math.log(1 + (n_docs - df[q] + 0.5) / (df[q] + 0.5))
            f = tf[q]
            score += idf * (f * (K1 + 1)) / (f + K1 * (1 - B + B * dl / avgdl))
        scores.append(score)
    return scores


def _normalize(values: List[float]) -> List[float]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        return [0.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def search_knowledge(
    db: Session,
    query: str,
    top_k: int = RAG_TOP_K,
    min_score: float = RAG_MIN_SCORE,
) -> List[Dict]:
    """向量 + BM25 混合检索，返回带来源与条款的命中片段。"""
    rows = (
        db.query(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .all()
    )
    if not rows:
        return []

    query_vec = embed(query)
    query_tokens = tokenize(query)

    vec_scores: List[float] = []
    bm25_scores: List[float] = []
    docs_tokens: List[List[str]] = []
    for chunk, doc in rows:
        docs_tokens.append(tokenize(f"{doc.title} {chunk.clause} {chunk.content}"))

    bm25_raw = _bm25_scores(query_tokens, docs_tokens)
    for (chunk, doc), bm in zip(rows, bm25_raw):
        chunk_vec = json_to_vector(chunk.embedding_json)
        vec_scores.append(cosine(query_vec, chunk_vec))
        bm25_scores.append(bm)

    vec_norm = _normalize(vec_scores)
    bm25_norm = _normalize(bm25_scores)
    # 仅 1 个分块时 min-max 归一化会恒为 0，改用原始相似度与 BM25 命中判定
    if len(rows) == 1:
        vec_norm = [max(0.0, vec_scores[0])]
        bm25_norm = [1.0 if bm25_scores[0] > 0 else 0.0]

    results: List[Dict] = []
    for i, (chunk, doc) in enumerate(rows):
        hybrid = 0.6 * vec_norm[i] + 0.4 * bm25_norm[i]
        if hybrid < min_score:
            continue
        results.append({
            "doc_id": doc.id,
            "title": doc.title,
            "clause": chunk.clause,
            "content": chunk.content,
            "score": round(float(hybrid), 4),
            "vector_score": round(float(vec_scores[i]), 4),
            "bm25_score": round(float(bm25_raw[i]), 4),
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_k]
