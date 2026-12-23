"""工具 1：adas_spec_rag —— 智驾规范 RAG 语义检索。"""
from typing import Dict, List

from sqlalchemy.orm import Session

from ...rag.retriever import search_knowledge


def adas_spec_rag(db: Session, query: str, top_k: int = 3) -> Dict:
    """从智驾规范文档中检索相关条款原文。"""
    if not query or not query.strip():
        return {"error": "query 不能为空", "hits": []}
    hits: List[Dict] = search_knowledge(db, query, top_k=top_k)
    return {
        "query": query,
        "hit_count": len(hits),
        "hits": [
            {
                "doc_id": h["doc_id"],
                "title": h["title"],
                "clause": h["clause"],
                "content": h["content"],
                "score": h["score"],
            }
            for h in hits
        ],
    }
