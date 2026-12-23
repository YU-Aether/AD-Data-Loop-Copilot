// 可折叠思考时间线：Thought → Tool Call → Observation → 图表/命中
import { useState } from "react";
import {
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileText,
  Loader2,
  Terminal,
  Wrench,
  XCircle,
} from "lucide-react";
import type { TimelineStep } from "../types";
import { TOOL_LABEL, prettyJson } from "../lib/format";

interface Props {
  steps: TimelineStep[];
  streaming: boolean;
}

function StepIcon({ step, streaming }: { step: TimelineStep; streaming: boolean }) {
  if (step.kind === "thought") {
    return <Brain size={13} className="text-accent" />;
  }
  if (step.kind === "tool_call") {
    return streaming ? (
      <Loader2 size={13} className="animate-spin text-warn" />
    ) : (
      <Wrench size={13} className="text-warn" />
    );
  }
  if (step.kind === "tool_result") {
    return step.ok ? (
      <CheckCircle2 size={13} className="text-ok" />
    ) : (
      <XCircle size={13} className="text-danger" />
    );
  }
  if (step.kind === "rag_hit") {
    return <FileText size={13} className="text-purple-300" />;
  }
  return <Terminal size={13} className="text-slate-400" />;
}

function stepTitle(step: TimelineStep): string {
  if (step.kind === "thought") return "思考 Thought";
  if (step.kind === "tool_call") {
    return `调用工具 ${TOOL_LABEL[step.tool || ""] || step.tool}${step.summary ? ` · ${step.summary}` : ""}`;
  }
  if (step.kind === "tool_result") {
    return `${step.ok ? "工具返回 Observation" : "工具执行失败"}${step.latency_ms !== undefined ? ` · ${step.latency_ms} ms` : ""}`;
  }
  if (step.kind === "rag_hit") return `RAG 命中 ${step.hits?.length ?? 0} 条原文`;
  return step.kind;
}

function StepBody({ step }: { step: TimelineStep }) {
  if (step.kind === "thought") {
    return <p className="whitespace-pre-wrap text-[13px] leading-relaxed text-slate-300">{step.content}</p>;
  }
  if (step.kind === "tool_call") {
    return (
      <pre className="max-h-52 overflow-auto rounded-lg border border-cockpit-700 bg-cockpit-950 p-2.5 font-mono text-[11px] leading-relaxed text-sky-300">
        {prettyJson(step.arguments || {})}
      </pre>
    );
  }
  if (step.kind === "tool_result") {
    if (!step.ok) {
      return (
        <div className="rounded-lg border border-danger/40 bg-danger/10 p-2.5 text-[12px] text-rose-300">
          {String(step.error || "工具执行异常，已作为 Observation 回喂给模型自我修正")}
        </div>
      );
    }
    return (
      <pre className="max-h-64 overflow-auto rounded-lg border border-cockpit-700 bg-cockpit-950 p-2.5 font-mono text-[11px] leading-relaxed text-slate-300">
        {prettyJson(step.observation)}
      </pre>
    );
  }
  if (step.kind === "rag_hit") {
    return (
      <div className="space-y-2">
        {step.query && <p className="text-[12px] text-slate-400">检索：{step.query}</p>}
        {(step.hits || []).map((h, i) => (
          <div key={i} className="rounded-lg border border-cockpit-700 bg-cockpit-950 p-2.5">
            <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
              <span className="font-medium text-purple-300">
                《{h.title}》{h.clause} 条
              </span>
              <span className="font-mono">score {h.score}</span>
            </div>
            <p className="line-clamp-4 text-[12px] leading-relaxed text-slate-300">{h.content}</p>
          </div>
        ))}
      </div>
    );
  }
  return null;
}

export default function ThoughtTimeline({ steps, streaming }: Props) {
  const [open, setOpen] = useState(true);
  const [expanded, setExpanded] = useState<Record<number, boolean>>({ 0: true });

  if (!steps.length) return null;

  const toolCount = steps.filter((s) => s.kind === "tool_call").length;

  return (
    <div className="mb-3 overflow-hidden rounded-xl border border-cockpit-700 bg-cockpit-850/70">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-3.5 py-2.5 text-left transition-colors hover:bg-cockpit-800/60"
      >
        <span className="flex items-center gap-2 text-[12px] font-medium text-slate-300">
          {streaming && steps.length > 0 && !steps.some((s) => s.kind === "tool_result" && s.step === steps[steps.length - 1]?.step) ? (
            <Loader2 size={13} className="animate-spin text-accent" />
          ) : (
            <Brain size={13} className="text-accent" />
          )}
          推理轨迹 · {steps.filter((s) => s.kind === "thought").length} 次思考 / {toolCount} 次工具调用
        </span>
        {open ? <ChevronDown size={15} className="text-slate-500" /> : <ChevronRight size={15} className="text-slate-500" />}
      </button>

      {open && (
        <ol className="relative space-y-2 border-t border-cockpit-700 px-3.5 py-3">
          {steps.map((step, idx) => {
            const isOpen = expanded[idx] ?? false;
            const isPending =
              streaming && step.kind === "tool_call" && !steps.some((s) => s.kind === "tool_result" && s.call_id === step.call_id);
            return (
              <li key={idx} className="relative pl-5">
                <span className="absolute left-0 top-1 flex h-4 w-4 items-center justify-center">
                  {isPending ? <Loader2 size={13} className="animate-spin text-warn" /> : <StepIcon step={step} streaming={streaming} />}
                </span>
                {idx < steps.length - 1 && <span className="absolute left-[6px] top-5 h-[calc(100%-4px)] w-px bg-cockpit-700" />}
                <button
                  type="button"
                  onClick={() => setExpanded((prev) => ({ ...prev, [idx]: !isOpen }))}
                  className="flex w-full items-center gap-1.5 text-left"
                >
                  {isOpen ? <ChevronDown size={12} className="text-slate-500" /> : <ChevronRight size={12} className="text-slate-500" />}
                  <span className="text-[12px] font-medium text-slate-200">{stepTitle(step)}</span>
                  {step.kind === "thought" && !isOpen && step.content && (
                    <span className="truncate text-[11px] text-slate-500">· {step.content}</span>
                  )}
                </button>
                {isOpen && (
                  <div className="mt-1.5">
                    <StepBody step={step} />
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
