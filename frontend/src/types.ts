// 全局类型定义：SSE 事件、消息、Trace、工单、文档

export interface LLMConfig {
  base_url: string;
  api_key: string;
  model: string;
  demo_mode: boolean;
}

export interface RagHit {
  doc_id: number;
  title: string;
  clause: string;
  content: string;
  score: number;
}

export interface KinematicsSeries {
  time_s: number[];
  speed_kmh: number[];
  rel_dist_m: number[];
  ttc_s: (number | null)[];
  brake_pressure_bar?: number[];
}

export interface ChartPayload {
  trip_id: string;
  title: string;
  scenario_tag?: string;
  takeover_level?: string;
  event_time_s: number;
  annotations: { t: number; label: string }[];
  summary?: {
    min_ttc_s?: number;
    speed_at_takeover_kmh?: number;
    min_rel_dist_m?: number;
  };
  series: KinematicsSeries;
}

export interface SimCheck {
  name: string;
  status: string;
  detail: string;
  baseline_status?: string;
  fix_key?: string;
  fixed_by?: string;
}

export interface SimCompareItem {
  name: string;
  baseline_status: string;
  retest_status: string;
  change: "improved" | "regressed" | "unchanged";
  detail: string;
  fixed_by: string;
}

export interface SimComparison {
  risk_score_before?: number;
  risk_score_after?: number;
  verdict_before?: string;
  verdict_after?: string;
  improved_count: number;
  regressed_count: number;
  items: SimCompareItem[];
}

export interface SimResult {
  verdict?: string;
  risk_score?: number;
  engine?: string;
  disclaimer?: string;
  mode?: string;
  round?: number;
  fixes_applied?: string[];
  checks?: SimCheck[];
  frames?: Record<string, any>[];
  metrics?: Record<string, any>;
  summary?: { total: number; pass: number; fail: number; fixed: number };
  comparison?: SimComparison;
  error?: string;
}

export interface SimFixCatalogItem {
  key: string;
  label: string;
  module: string;
  check: string;
  effect: string;
}

export interface SimRetestRecord {
  round: number;
  at: string;
  verdict: string;
  risk_score: number;
  fix_commit: string;
  fix_items: string[];
  improved_count: number;
  regressed_count: number;
  summary?: { total: number; pass: number; fail: number; fixed: number };
}

export interface SimIssueTypeInfo {
  key: string;
  label: string;
  prefix: string;
  goal: string;
}

export interface SimIssue {
  id: number;
  trip_id: string;
  issue_type: string;
  assignee: string;
  scenario_tags: string[];
  module: string;
  priority: string;
  title: string;
  description: string;
  status: string;
  sim_status: string;
  sim_provider: string;
  sim_task_id: string;
  sim_result: SimResult;
  sim_log: string;
  sim_dispatched_at?: string | null;
  sim_finished_at?: string | null;
  fix_plan: string;
  fix_owner: string;
  fix_commit: string;
  fix_items: string[];
  fix_registered_at?: string | null;
  baseline_result: SimResult;
  retest_count: number;
  retest_history: SimRetestRecord[];
  created_at: string;
}

export interface DocumentItem {
  id: number;
  title: string;
  filename: string;
  source_type: string;
  chunk_count: number;
  created_at: string;
}

export interface SessionItem {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface SessionDetail extends SessionItem {
  messages: MessageOut[];
}

export interface MessageOut {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  trace_id?: string | null;
  created_at: string;
}

export interface TraceItem {
  id: string;
  session_id?: string | null;
  message_id?: string | null;
  mode: string;
  model: string;
  steps: number;
  tool_calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  elapsed_ms: number;
  events: { event: string; data: Record<string, unknown> }[];
  created_at: string;
}

// 时间线步骤（思考 / 工具调用 / 工具返回 / 图表 / RAG 命中）
export interface TimelineStep {
  kind: "thought" | "tool_call" | "tool_result" | "chart" | "rag_hit" | "sim_issue";
  step: number;
  call_id?: string;
  tool?: string;
  summary?: string;
  arguments?: Record<string, unknown>;
  content?: string;
  ok?: boolean;
  latency_ms?: number;
  observation?: unknown;
  error?: string | null;
  chart?: ChartPayload;
  hits?: RagHit[];
  query?: string;
  issue?: SimIssue;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timeline: TimelineStep[];
  charts: ChartPayload[];
  status: "streaming" | "done" | "error" | "aborted";
  error?: string;
  trace?: TraceSummary;
  sessionId?: string;
}

export interface TraceSummary {
  trace_id: string;
  mode: string;
  model: string;
  steps: number;
  tool_calls: number;
  tokens: { prompt: number; completion: number; total: number };
  elapsed_ms: number;
  finish_reason: string;
}

export interface SSEEvent {
  event: string;
  data: Record<string, any>;
}
