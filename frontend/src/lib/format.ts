// 格式化工具函数

export function formatTime(iso: string): string {
  if (!iso) return "-";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  if (Number.isNaN(d.getTime())) return iso.slice(0, 19).replace("T", " ");
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function formatMs(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatNumber(n: number): string {
  return new Intl.NumberFormat("zh-CN").format(n);
}

export const PRIORITY_STYLE: Record<string, string> = {
  P0: "bg-danger/15 text-danger border-danger/40",
  P1: "bg-warn/15 text-warn border-warn/40",
  P2: "bg-accent/15 text-accent border-accent/40",
  P3: "bg-ok/15 text-ok border-ok/40",
};

export const STATUS_LABEL: Record<string, string> = {
  open: "待处理",
  in_progress: "处理中",
  resolved: "已解决",
  closed: "已关闭",
};

export const SIM_STATUS_LABEL: Record<string, string> = {
  idle: "未仿真",
  queued: "已入队",
  running: "仿真中",
  passed: "仿真通过",
  failed: "仿真未通过",
  error: "仿真异常",
};

export const SIM_STATUS_STYLE: Record<string, string> = {
  idle: "border-cockpit-600 bg-cockpit-800 text-slate-400",
  queued: "border-accent/30 bg-accent/10 text-accent",
  running: "border-accent/30 bg-accent/10 text-accent",
  passed: "border-ok/40 bg-ok/15 text-ok",
  failed: "border-danger/40 bg-danger/15 text-danger",
  error: "border-warn/40 bg-warn/15 text-warn",
};

export const MODULE_STYLE: Record<string, string> = {
  Perception: "bg-purple-500/15 text-purple-300 border-purple-500/30",
  Planning: "bg-accent/15 text-accent border-accent/30",
  Control: "bg-ok/15 text-ok border-ok/30",
};

export const ISSUE_TYPE_LABEL: Record<string, string> = {
  sim_regression: "仿真回归",
  data_collection: "数据补采",
  spec_revision: "规范修订",
  model_training: "模型训练",
};

export const ISSUE_TYPE_STYLE: Record<string, string> = {
  sim_regression: "border-sky-500/35 bg-sky-500/15 text-sky-300",
  data_collection: "border-teal-500/35 bg-teal-500/15 text-teal-300",
  spec_revision: "border-amber-500/35 bg-amber-500/15 text-amber-300",
  model_training: "border-violet-500/35 bg-violet-500/15 text-violet-300",
};

export const TOOL_LABEL: Record<string, string> = {
  adas_spec_rag: "规范检索 RAG",
  roadtest_telemetry_sql: "路测日志 SQL",
  render_kinematics_chart: "运动学图表",
  create_sim_issue: "创建闭环工单",
};

export function prettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
