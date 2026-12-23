// 模型设置弹窗：Base URL / API Key / Model / Demo Mock 开关
import { useEffect, useState } from "react";
import { Check, FlaskConical, KeyRound, Server, X } from "lucide-react";
import type { LLMConfig } from "../types";

interface Props {
  open: boolean;
  config: LLMConfig;
  onSave: (config: LLMConfig) => void;
  onClose: () => void;
}

const PRESETS: { label: string; base_url: string; model: string }[] = [
  { label: "OpenAI", base_url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  { label: "DeepSeek", base_url: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  { label: "通义千问", base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  { label: "Ollama 本地", base_url: "http://localhost:11434/v1", model: "qwen2.5:7b" },
];

export default function SettingsModal({ open, config, onSave, onClose }: Props) {
  const [draft, setDraft] = useState<LLMConfig>(config);

  useEffect(() => {
    if (open) setDraft(config);
  }, [open, config]);

  if (!open) return null;

  const demoActive = draft.demo_mode || !draft.api_key.trim();

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div
        className="w-full max-w-lg rounded-2xl border border-cockpit-600 bg-cockpit-900 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-cockpit-700 px-5 py-4">
          <div className="flex items-center gap-2 text-[14px] font-semibold text-slate-100">
            <Server size={16} className="text-accent" />
            模型与运行模式设置
          </div>
          <button type="button" onClick={onClose} className="rounded p-1 text-slate-500 hover:bg-cockpit-800 hover:text-slate-200">
            <X size={16} />
          </button>
        </div>

        <div className="space-y-4 px-5 py-4">
          <div className="rounded-xl border border-cockpit-700 bg-cockpit-850 p-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FlaskConical size={15} className="text-warn" />
                <div>
                  <div className="text-[13px] font-medium text-slate-100">Demo Mock 模式（无需 API Key）</div>
                  <div className="text-[11px] text-slate-500">真实查询本地 SQLite 与 RAG，模拟完整推理轨迹，零成本稳定演示</div>
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={draft.demo_mode}
                onClick={() => setDraft({ ...draft, demo_mode: !draft.demo_mode })}
                className={`relative h-6 w-11 shrink-0 rounded-full border transition-colors ${
                  draft.demo_mode ? "border-accent/50 bg-accent/30" : "border-cockpit-600 bg-cockpit-800"
                }`}
              >
                <span
                  className={`absolute top-0.5 rounded-full transition-all ${
                    draft.demo_mode ? "left-[22px] bg-accent" : "left-0.5 bg-slate-500"
                  }`}
                  style={{ width: 18, height: 18 }}
                />
              </button>
            </div>
            {demoActive && (
              <div className="mt-2 rounded-lg border border-warn/30 bg-warn/10 px-2.5 py-1.5 text-[11px] text-amber-300">
                当前将使用 Demo Mock 引擎运行（{draft.demo_mode ? "已手动开启" : "未填写 API Key 自动降级"}）
              </div>
            )}
          </div>

          <div>
            <label className="mb-1.5 block text-[12px] text-slate-400">快速预设</label>
            <div className="flex flex-wrap gap-1.5">
              {PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => setDraft({ ...draft, base_url: p.base_url, model: p.model })}
                  className={`rounded-md border px-2.5 py-1 text-[11px] transition-colors ${
                    draft.base_url === p.base_url
                      ? "border-accent/50 bg-accent/15 text-accent"
                      : "border-cockpit-600 bg-cockpit-850 text-slate-300 hover:border-accent/40"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-[12px] text-slate-400">Base URL</label>
            <input
              value={draft.base_url}
              onChange={(e) => setDraft({ ...draft, base_url: e.target.value })}
              placeholder="https://api.openai.com/v1"
              className="w-full rounded-lg border border-cockpit-600 bg-cockpit-950 px-3 py-2 font-mono text-[12px] text-slate-200 outline-none focus:border-accent/60"
            />
          </div>

          <div>
            <label className="mb-1.5 flex items-center gap-1 text-[12px] text-slate-400">
              <KeyRound size={12} /> API Key
            </label>
            <input
              type="password"
              value={draft.api_key}
              onChange={(e) => setDraft({ ...draft, api_key: e.target.value })}
              placeholder="sk-...（仅保存在浏览器 localStorage）"
              className="w-full rounded-lg border border-cockpit-600 bg-cockpit-950 px-3 py-2 font-mono text-[12px] text-slate-200 outline-none focus:border-accent/60"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-[12px] text-slate-400">Model Name</label>
            <input
              value={draft.model}
              onChange={(e) => setDraft({ ...draft, model: e.target.value })}
              placeholder="gpt-4o-mini"
              className="w-full rounded-lg border border-cockpit-600 bg-cockpit-950 px-3 py-2 font-mono text-[12px] text-slate-200 outline-none focus:border-accent/60"
            />
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-cockpit-700 px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-cockpit-600 px-3.5 py-1.5 text-[12px] text-slate-300 hover:bg-cockpit-800"
          >
            取消
          </button>
          <button
            type="button"
            onClick={() => {
              onSave(draft);
              onClose();
            }}
            className="flex items-center gap-1.5 rounded-lg border border-accent/50 bg-accent/20 px-3.5 py-1.5 text-[12px] font-medium text-accent hover:bg-accent/30"
          >
            <Check size={13} />
            保存设置
          </button>
        </div>
      </div>
    </div>
  );
}
