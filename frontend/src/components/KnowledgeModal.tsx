// 知识库管理弹窗：文档列表 / 上传 TXT·MD / 删除 / 检索调试
import { useRef, useState } from "react";
import { BookOpen, FileText, Search, Trash2, Upload, X } from "lucide-react";
import type { DocumentItem, RagHit } from "../types";
import { api } from "../lib/api";
import { formatTime } from "../lib/format";

interface Props {
  open: boolean;
  documents: DocumentItem[];
  onClose: () => void;
  onChanged: () => void;
}

export default function KnowledgeModal({ open, documents, onClose, onChanged }: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<RagHit[] | null>(null);

  if (!open) return null;

  const handleUpload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) {
      setMessage({ ok: false, text: "请先选择 .md 或 .txt 文件" });
      return;
    }
    setUploading(true);
    setMessage(null);
    try {
      const doc = await api.uploadDocument(file, title.trim() || file.name.replace(/\.(md|txt)$/i, ""));
      setMessage({ ok: true, text: `已入库《${doc.title}》，切片 ${doc.chunk_count} 个` });
      setTitle("");
      if (fileRef.current) fileRef.current.value = "";
      onChanged();
    } catch (err: any) {
      setMessage({ ok: false, text: `上传失败：${err?.message || err}` });
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await api.deleteDocument(id);
      setMessage({ ok: true, text: "文档已删除" });
      onChanged();
    } catch (err: any) {
      setMessage({ ok: false, text: `删除失败：${err?.message || err}` });
    }
  };

  const handleSearch = async () => {
    if (!query.trim()) return;
    setSearching(true);
    setMessage(null);
    try {
      const res = await api.searchKnowledge(query.trim(), 3);
      setHits((res.hits || []) as RagHit[]);
    } catch (err: any) {
      setMessage({ ok: false, text: `检索失败：${err?.message || err}` });
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div
        className="flex max-h-[86vh] w-full max-w-2xl flex-col rounded-2xl border border-cockpit-600 bg-cockpit-900 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-cockpit-700 px-5 py-4">
          <div className="flex items-center gap-2 text-[14px] font-semibold text-slate-100">
            <BookOpen size={16} className="text-accent" />
            知识库管理（ODD 规范 / 安全标准）
          </div>
          <button type="button" onClick={onClose} className="rounded p-1 text-slate-500 hover:bg-cockpit-800 hover:text-slate-200">
            <X size={16} />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <div className="rounded-xl border border-cockpit-700 bg-cockpit-850 p-3">
            <div className="mb-2 text-[12px] font-medium text-slate-300">上传新文档（TXT / MD）</div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={fileRef}
                type="file"
                accept=".md,.txt,text/markdown,text/plain"
                className="max-w-[220px] text-[11px] text-slate-400 file:mr-2 file:rounded-md file:border file:border-cockpit-600 file:bg-cockpit-800 file:px-2 file:py-1 file:text-[11px] file:text-slate-300"
              />
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="文档标题（可选）"
                className="min-w-[140px] flex-1 rounded-lg border border-cockpit-600 bg-cockpit-950 px-2.5 py-1.5 text-[12px] text-slate-200 outline-none focus:border-accent/60"
              />
              <button
                type="button"
                disabled={uploading}
                onClick={handleUpload}
                className="flex items-center gap-1.5 rounded-lg border border-accent/50 bg-accent/15 px-3 py-1.5 text-[12px] text-accent hover:bg-accent/25 disabled:opacity-50"
              >
                <Upload size={13} />
                {uploading ? "入库中..." : "上传入库"}
              </button>
            </div>
          </div>

          {message && (
            <div
              className={`rounded-lg border px-3 py-2 text-[12px] ${
                message.ok ? "border-ok/40 bg-ok/10 text-emerald-300" : "border-danger/40 bg-danger/10 text-rose-300"
              }`}
            >
              {message.text}
            </div>
          )}

          <div>
            <div className="mb-2 text-[12px] font-medium text-slate-300">已入库文档（{documents.length}）</div>
            <div className="space-y-1.5">
              {documents.length === 0 && (
                <div className="rounded-lg border border-dashed border-cockpit-700 py-5 text-center text-[12px] text-slate-600">
                  暂无文档
                </div>
              )}
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-cockpit-700 bg-cockpit-850 px-3 py-2"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <FileText size={14} className="shrink-0 text-purple-300" />
                    <div className="min-w-0">
                      <div className="truncate text-[12px] text-slate-200">{doc.title}</div>
                      <div className="text-[10px] text-slate-500">
                        {doc.filename} · {doc.chunk_count} 切片 · {doc.source_type} · {formatTime(doc.created_at)}
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDelete(doc.id)}
                    className="shrink-0 rounded p-1 text-slate-600 hover:bg-danger/15 hover:text-danger"
                    title="删除文档及其切片"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-cockpit-700 bg-cockpit-850 p-3">
            <div className="mb-2 text-[12px] font-medium text-slate-300">检索调试（向量 + BM25 混合）</div>
            <div className="flex items-center gap-2">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleSearch();
                }}
                placeholder="例如：暴雨 夜间 ODD 限制"
                className="flex-1 rounded-lg border border-cockpit-600 bg-cockpit-950 px-2.5 py-1.5 text-[12px] text-slate-200 outline-none focus:border-accent/60"
              />
              <button
                type="button"
                disabled={searching}
                onClick={handleSearch}
                className="flex items-center gap-1.5 rounded-lg border border-cockpit-600 bg-cockpit-800 px-3 py-1.5 text-[12px] text-slate-200 hover:border-accent/40 disabled:opacity-50"
              >
                <Search size={13} />
                {searching ? "检索中..." : "检索"}
              </button>
            </div>
            {hits && (
              <div className="mt-2.5 space-y-2">
                {hits.length === 0 && <div className="text-[11px] text-slate-500">未命中任何片段</div>}
                {hits.map((h, i) => (
                  <div key={i} className="rounded-lg border border-cockpit-700 bg-cockpit-950 p-2.5">
                    <div className="mb-1 flex justify-between text-[11px]">
                      <span className="font-medium text-purple-300">
                        《{h.title}》{h.clause} 条
                      </span>
                      <span className="font-mono text-slate-500">score {h.score}</span>
                    </div>
                    <p className="text-[11px] leading-relaxed text-slate-400">{h.content}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
