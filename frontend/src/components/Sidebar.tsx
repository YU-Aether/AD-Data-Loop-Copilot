// 左侧栏：会话历史 + 新建对话 + 知识库入口
import { BookOpen, MessageSquarePlus, Plus, Settings2, Trash2 } from "lucide-react";
import type { SessionItem } from "../types";

interface Props {
  sessions: SessionItem[];
  activeSessionId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onOpenKnowledge: () => void;
  onOpenSettings: () => void;
}

export default function Sidebar({
  sessions,
  activeSessionId,
  onSelect,
  onNew,
  onDelete,
  onOpenKnowledge,
  onOpenSettings,
}: Props) {
  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-cockpit-700 bg-cockpit-900">
      <div className="border-b border-cockpit-700 px-4 py-4">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-accent/40 bg-accent/15">
            <span className="text-[13px] font-bold text-accent">AD</span>
          </div>
          <div className="min-w-0">
            <div className="truncate text-[13px] font-semibold text-slate-100">Data-Loop Copilot</div>
            <div className="text-[10px] text-slate-500">智驾 Corner Case Agent</div>
          </div>
        </div>
      </div>

      <div className="p-3">
        <button
          type="button"
          onClick={onNew}
          className="flex w-full items-center justify-center gap-2 rounded-lg border border-accent/40 bg-accent/10 px-3 py-2 text-[13px] font-medium text-accent transition-colors hover:bg-accent/20"
        >
          <Plus size={15} />
          新建对话
        </button>
      </div>

      <div className="flex items-center justify-between px-4 pb-1.5 pt-1">
        <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">会话历史</span>
        <span className="text-[11px] text-slate-600">{sessions.length}</span>
      </div>

      <div className="flex-1 space-y-1 overflow-y-auto px-2.5 pb-3">
        {sessions.length === 0 && (
          <div className="px-2 py-6 text-center text-[12px] text-slate-600">
            <MessageSquarePlus size={20} className="mx-auto mb-2 opacity-40" />
            暂无会话，点击上方新建
          </div>
        )}
        {sessions.map((s) => {
          const active = s.id === activeSessionId;
          return (
            <div
              key={s.id}
              className={`group flex items-center gap-1.5 rounded-lg border px-2.5 py-2 transition-colors ${
                active
                  ? "border-accent/35 bg-accent/10"
                  : "border-transparent hover:border-cockpit-700 hover:bg-cockpit-850"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelect(s.id)}
                className="min-w-0 flex-1 text-left"
                title={s.title}
              >
                <div className={`truncate text-[12px] ${active ? "text-accent" : "text-slate-300"}`}>{s.title}</div>
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onDelete(s.id);
                }}
                className="shrink-0 rounded p-1 text-slate-600 opacity-0 transition-colors hover:bg-danger/15 hover:text-danger group-hover:opacity-100"
                title="删除会话"
              >
                <Trash2 size={12} />
              </button>
            </div>
          );
        })}
      </div>

      <div className="space-y-1.5 border-t border-cockpit-700 p-3">
        <button
          type="button"
          onClick={onOpenKnowledge}
          className="flex w-full items-center gap-2 rounded-lg border border-cockpit-700 bg-cockpit-850 px-3 py-2 text-[12px] text-slate-300 transition-colors hover:border-accent/40 hover:text-accent"
        >
          <BookOpen size={14} />
          知识库管理
        </button>
        <button
          type="button"
          onClick={onOpenSettings}
          className="flex w-full items-center gap-2 rounded-lg border border-cockpit-700 bg-cockpit-850 px-3 py-2 text-[12px] text-slate-300 transition-colors hover:border-accent/40 hover:text-accent"
        >
          <Settings2 size={14} />
          模型设置
        </button>
      </div>
    </aside>
  );
}
