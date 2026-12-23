// 右侧 Trace 监控面板：当前对话耗时、Tokens、工具次数、RAG 命中原文
import { Activity, Clock, Cpu, FileSearch, Layers, Wrench } from "lucide-react";
import type { ChatMessage, RagHit, TraceSummary } from "../types";
import { formatMs, formatNumber } from "../lib/format";

interface Props {
  messages: ChatMessage[];
  activeTrace: TraceSummary | null;
}

function Metric({ icon: Icon, label, value }: { icon: typeof Clock; label: string; value: string }) {
  return (
    <div className="rounded-lg border border-cockpit-700 bg-cockpit-850 px-3 py-2.5">
      <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-wide text-slate-500">
        <Icon size={11} />
        {label}
      </div>
      <div className="font-mono text-[15px] font-semibold text-slate-100">{value}</div>
    </div>
  );
}

export default function TracePanel({ messages, activeTrace }: Props) {
  const trace = activeTrace || [...messages].reverse().find((m) => m.trace)?.trace || null;

  // 从当前会话全部消息中汇总 RAG 命中
  const ragHits: { query: string; hits: RagHit[] }[] = [];
  for (const m of messages) {
    for (const step of m.timeline) {
      if (step.kind === "rag_hit" && step.hits?.length) {
        ragHits.push({ query: step.query || "", hits: step.hits });
      }
    }
  }

  if (!trace) {
    return (
      <div className="flex h-full flex-col items-center justify-center px-6 text-center">
        <Activity size={26} className="mb-3 text-slate-700" />
        <p className="text-[12px] leading-relaxed text-slate-500">
          暂无 Trace 数据
          <br />
          发送一条消息后，这里将展示耗时、Tokens、工具调用次数与 RAG 命中原文
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3 p-3">
      <div className="grid grid-cols-2 gap-2">
        <Metric icon={Clock} label="耗时" value={formatMs(trace.elapsed_ms)} />
        <Metric icon={Cpu} label="总 Tokens" value={formatNumber(trace.tokens.total)} />
        <Metric icon={Wrench} label="工具调用" value={`${trace.tool_calls} 次`} />
        <Metric icon={Layers} label="推理步数" value={`${trace.steps} 步`} />
      </div>

      <div className="rounded-lg border border-cockpit-700 bg-cockpit-850 p-3">
        <div className="mb-2 text-[11px] font-medium text-slate-400">Token 明细</div>
        <div className="space-y-1.5 font-mono text-[11px]">
          <div className="flex justify-between">
            <span className="text-slate-500">Prompt</span>
            <span className="text-slate-200">{formatNumber(trace.tokens.prompt)}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Completion</span>
            <span className="text-slate-200">{formatNumber(trace.tokens.completion)}</span>
          </div>
          <div className="flex justify-between border-t border-cockpit-700 pt-1.5">
            <span className="text-slate-400">Total</span>
            <span className="text-accent">{formatNumber(trace.tokens.total)}</span>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-1.5 text-[10px]">
          <span className="rounded border border-cockpit-600 bg-cockpit-900 px-1.5 py-0.5 text-slate-400">
            mode: {trace.mode}
          </span>
          <span className="rounded border border-cockpit-600 bg-cockpit-900 px-1.5 py-0.5 font-mono text-slate-400">
            {trace.model}
          </span>
          <span className="rounded border border-cockpit-600 bg-cockpit-900 px-1.5 py-0.5 font-mono text-slate-500">
            {trace.trace_id.slice(0, 12)}
          </span>
        </div>
      </div>

      <div>
        <div className="mb-2 flex items-center gap-1.5 px-1 text-[11px] font-medium text-slate-400">
          <FileSearch size={12} />
          RAG 命中原文 ({ragHits.length})
        </div>
        {ragHits.length === 0 ? (
          <div className="rounded-lg border border-dashed border-cockpit-700 px-3 py-4 text-center text-[11px] text-slate-600">
            本轮未触发 adas_spec_rag 检索
          </div>
        ) : (
          <div className="space-y-2">
            {ragHits.map((group, gi) => (
              <div key={gi} className="space-y-1.5">
                {group.query && (
                  <div className="px-1 text-[11px] text-slate-500">
                    查询：<span className="text-slate-400">{group.query}</span>
                  </div>
                )}
                {group.hits.map((h, hi) => (
                  <div key={hi} className="rounded-lg border border-cockpit-700 bg-cockpit-850 p-2.5">
                    <div className="mb-1 flex items-center justify-between text-[11px]">
                      <span className="font-medium text-purple-300">
                        《{h.title}》{h.clause} 条
                      </span>
                      <span className="font-mono text-slate-500">{h.score}</span>
                    </div>
                    <p className="max-h-28 overflow-y-auto text-[11px] leading-relaxed text-slate-400">{h.content}</p>
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
