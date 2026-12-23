// 对话主面板：头部工具栏、消息列表、输入框与停止按钮
import { useEffect, useRef, useState } from "react";
import { FlaskConical, Send, Settings2, Square, Trash2 } from "lucide-react";
import type { ChatMessage, LLMConfig } from "../types";
import MessageBubble from "./MessageBubble";
import PresetPrompts from "./PresetPrompts";

interface Props {
  title: string;
  messages: ChatMessage[];
  config: LLMConfig;
  streaming: boolean;
  onSend: (text: string) => void;
  onStop: () => void;
  onOpenSettings: () => void;
  onClearMessages: () => void;
}

export default function ChatPanel({
  title,
  messages,
  config,
  streaming,
  onSend,
  onStop,
  onOpenSettings,
  onClearMessages,
}: Props) {
  const [input, setInput] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const stickRef = useRef(true);
  const lastScrollTopRef = useRef(0);

  const demoActive = config.demo_mode || !config.api_key.trim();

  useEffect(() => {
    const el = listRef.current;
    if (!el) return;
    if (stickRef.current) el.scrollTop = el.scrollHeight;
    lastScrollTopRef.current = el.scrollTop;
  }, [messages]);

  useEffect(() => {
    stickRef.current = true;
  }, [title]);

  const submit = (text?: string) => {
    const value = (text ?? input).trim();
    if (!value || streaming) return;
    stickRef.current = true;
    onSend(value);
    if (!text) setInput("");
  };

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-cockpit-950">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-cockpit-700 bg-cockpit-900/80 px-4 backdrop-blur">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="h-2 w-2 shrink-0 rounded-full bg-ok pulse-dot" />
          <h2 className="truncate text-[14px] font-medium text-slate-100">{title || "新对话"}</h2>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onOpenSettings}
            className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] transition-colors ${
              demoActive
                ? "border-warn/40 bg-warn/10 text-amber-300 hover:bg-warn/20"
                : "border-cockpit-600 bg-cockpit-850 text-slate-300 hover:border-accent/40 hover:text-accent"
            }`}
            title="模型与运行模式设置"
          >
            <FlaskConical size={12} />
            {demoActive ? "Demo Mock" : config.model || "模型"}
          </button>
          <button
            type="button"
            onClick={onOpenSettings}
            className="rounded-lg border border-cockpit-600 bg-cockpit-850 p-1.5 text-slate-400 hover:border-accent/40 hover:text-accent"
            title="设置"
          >
            <Settings2 size={14} />
          </button>
          {messages.length > 0 && (
            <button
              type="button"
              onClick={onClearMessages}
              disabled={streaming}
              className="rounded-lg border border-cockpit-600 bg-cockpit-850 p-1.5 text-slate-400 hover:border-danger/40 hover:text-danger disabled:opacity-40"
              title="清空当前会话消息"
            >
              <Trash2 size={14} />
            </button>
          )}
        </div>
      </header>

      <div
        ref={listRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
          const scrolledUp = el.scrollTop < lastScrollTopRef.current - 4;
          if (scrolledUp) stickRef.current = false;
          else if (nearBottom) stickRef.current = true;
          lastScrollTopRef.current = el.scrollTop;
        }}
        className="min-h-0 flex-1 overflow-y-auto"
      >
        {messages.length === 0 ? (
          <PresetPrompts onSelect={(p) => submit(p)} disabled={streaming} />
        ) : (
          <div className="mx-auto max-w-3xl space-y-5 px-4 py-5">
            {messages.map((m) => (
              <MessageBubble key={m.id} message={m} />
            ))}
          </div>
        )}
      </div>

      <div className="shrink-0 border-t border-cockpit-700 bg-cockpit-900/80 px-4 py-3">
        <div className="mx-auto max-w-3xl">
          <div className="flex items-end gap-2 rounded-2xl border border-cockpit-600 bg-cockpit-850 p-2 focus-within:border-accent/50">
            <textarea
              ref={textareaRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submit();
                }
              }}
              rows={1}
              disabled={streaming}
              placeholder={
                streaming
                  ? "Agent 正在思考与调用工具..."
                  : "询问接管率统计、特定 Trip 详情或 ODD 判定，Enter 发送 / Shift+Enter 换行"
              }
              className="max-h-36 min-h-[36px] flex-1 resize-none bg-transparent px-2 py-1.5 text-[13px] leading-relaxed text-slate-100 outline-none placeholder:text-slate-600 disabled:opacity-60"
              style={{ height: "auto" }}
            />
            {streaming ? (
              <button
                type="button"
                onClick={onStop}
                className="flex h-9 shrink-0 items-center gap-1.5 rounded-xl border border-danger/50 bg-danger/15 px-3.5 text-[12px] font-medium text-danger hover:bg-danger/25"
              >
                <Square size={12} fill="currentColor" />
                停止
              </button>
            ) : (
              <button
                type="button"
                onClick={() => submit()}
                disabled={!input.trim()}
                className="flex h-9 shrink-0 items-center gap-1.5 rounded-xl border border-accent/50 bg-accent/20 px-3.5 text-[12px] font-medium text-accent transition-colors hover:bg-accent/30 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Send size={13} />
                发送
              </button>
            )}
          </div>
          <div className="mt-1.5 flex items-center justify-between px-1 text-[10px] text-slate-600">
            <span>
              {demoActive ? "Demo Mock 引擎 · 真实查询本地 SQLite 与 RAG" : `直连 ${config.base_url} · ${config.model}`}
            </span>
            <span>max_steps=6 · SSE 流式</span>
          </div>
        </div>
      </div>
    </main>
  );
}
