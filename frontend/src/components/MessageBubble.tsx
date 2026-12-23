// 单条聊天消息：用户气泡 / 助手气泡（时间线 + 图表 + Markdown 回答 + Trace 指标）
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AlertTriangle, Bot, Clock, Cpu, Loader2, User, Wrench } from "lucide-react";
import type { ChatMessage } from "../types";
import ThoughtTimeline from "./ThoughtTimeline";
import KinematicsChart from "./KinematicsChart";
import { formatMs, formatNumber } from "../lib/format";

interface Props {
  message: ChatMessage;
}

export default function MessageBubble({ message }: Props) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end gap-2.5">
        <div className="max-w-[78%] rounded-2xl rounded-tr-sm border border-accent/25 bg-accent/10 px-4 py-2.5 text-[14px] leading-relaxed text-slate-100">
          {message.content}
        </div>
        <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-cockpit-600 bg-cockpit-800">
          <User size={14} className="text-slate-300" />
        </div>
      </div>
    );
  }

  const streaming = message.status === "streaming";
  const trace = message.trace;

  return (
    <div className="flex gap-2.5">
      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-accent/40 bg-accent/15">
        <Bot size={14} className="text-accent" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="rounded-2xl rounded-tl-sm border border-cockpit-700 bg-cockpit-850 px-4 py-3">
          <ThoughtTimeline steps={message.timeline} streaming={streaming} />

          {message.charts.map((chart, idx) => (
            <KinematicsChart key={`${chart.trip_id}-${idx}`} chart={chart} />
          ))}

          {message.content ? (
            <div className="md-body">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
              {streaming && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-accent align-middle" />}
            </div>
          ) : streaming ? (
            <div className="flex items-center gap-2 py-1 text-[13px] text-slate-400">
              <Loader2 size={14} className="animate-spin text-accent" />
              Agent 正在推理并调用工具...
            </div>
          ) : null}

          {message.error && (
            <div className="mt-3 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-rose-300">
              <AlertTriangle size={14} className="mt-0.5 shrink-0" />
              <span>{message.error}</span>
            </div>
          )}

          {message.status === "aborted" && (
            <div className="mt-3 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-[12px] text-amber-300">
              生成已中断（连接已断开）。
            </div>
          )}
        </div>

        {trace && (
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 px-1 text-[11px] text-slate-500">
            <span className="flex items-center gap-1">
              <Cpu size={11} />
              {trace.mode === "mock" ? "Demo Mock" : trace.model}
            </span>
            <span className="flex items-center gap-1">
              <Wrench size={11} />
              {trace.steps} 步 / {trace.tool_calls} 次工具
            </span>
            <span className="flex items-center gap-1">
              <Clock size={11} />
              {formatMs(trace.elapsed_ms)}
            </span>
            <span>Tokens {formatNumber(trace.tokens.total)}</span>
            {trace.trace_id && <span className="font-mono">trace {trace.trace_id.slice(0, 8)}</span>}
          </div>
        )}
      </div>
    </div>
  );
}
