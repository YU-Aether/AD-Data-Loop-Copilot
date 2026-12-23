"""知识库路由：文档列表、上传（TXT/MD）、删除、检索调试。"""
from typing import List

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..database import get_db
from ..db.models import Document, DocumentChunk
from ..db.schemas import DocumentOut, KnowledgeSearchRequest
from ..rag.chunker import chunk_markdown
from ..rag.retriever import index_document, search_knowledge

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])

ALLOWED_EXT = {".txt", ".md", ".markdown"}


@router.get("/documents", response_model=List[DocumentOut])
def list_documents(db: Session = Depends(get_db)):
    return db.query(Document).order_by(Document.created_at.desc()).all()


@router.post("/upload", response_model=DocumentOut)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    db: Session = Depends(get_db),
):
    filename = file.filename or "untitled.md"
    lower = filename.lower()
    if not any(lower.endswith(ext) for ext in ALLOWED_EXT):
        raise HTTPException(status_code=400, detail="仅支持上传 .txt / .md / .markdown 文档")
    raw = await file.read()
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文档不能超过 2MB")
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            content = raw.decode("gbk")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="文档编码无法识别，请使用 UTF-8")
    if not content.strip():
        raise HTTPException(status_code=400, detail="文档内容为空")

    doc = Document(
        title=(title.strip() or filename.rsplit(".", 1)[0])[:200],
        filename=filename,
        source_type="upload",
        content=content,
    )
    db.add(doc)
    db.flush()
    chunks = chunk_markdown(content)
    if not chunks:
        chunks = [{"clause": "正文", "content": content.strip()}]
    doc.chunk_count = len(chunks)
    index_document(db, doc, chunks)
    db.commit()
    db.refresh(doc)
    return doc


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc_id).delete()
    db.delete(doc)
    db.commit()
    return {"ok": True, "deleted": doc_id}


@router.post("/search")
def search_documents(payload: KnowledgeSearchRequest, db: Session = Depends(get_db)):
    hits = search_knowledge(db, payload.query, top_k=max(1, min(payload.top_k, 10)))
    return {"query": payload.query, "hit_count": len(hits), "hits": hits}
