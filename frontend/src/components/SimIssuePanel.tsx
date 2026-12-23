// 仿真工单面板：实时展示 sim_issues，支持仿真下发、修复登记、复测对比、状态流转与删除
import { useMemo, useState } from "react";
import { Bug, ChevronDown, ChevronRight, FlaskConical, RefreshCw, Trash2, Wrench } from "lucide-react";
import type { SimFixCatalogItem, SimIssue } from "../types";
import {
  ISSUE_TYPE_LABEL,
  ISSUE_TYPE_STYLE,
  MODULE_STYLE,
  PRIORITY_STYLE,
  SIM_STATUS_LABEL,
  SIM_STATUS_STYLE,
  STATUS_LABEL,
  formatTime,
} from "../lib/format";

interface Props {
  issues: SimIssue[];
  loading: boolean;
  onRefresh: () => void;
  onStatusChange: (id: number, status: string) => void;
  onDelete: (id: number) => void;
  onDispatch: (id: number) => Promise<void> | void;
  onRegisterFix: (
    id: number,
    payload: { fix_plan: string; fix_owner?: string; fix_commit?: string; fix_items?: string[] }
  ) => Promise<void> | void;
  fixCatalog: SimFixCatalogItem[];
}

const STATUS_FLOW: Record<string, string[]> = {
  open: ["in_progress", "resolved"],
  in_progress: ["resolved"],
  resolved: ["closed", "open"],
  closed: ["open"],
};

// 修复登记表单状态
interface FixFormState {
  plan: string;
  owner: string;
  commit: string;
  items: string[];
}

export default function SimIssuePanel({
  issues,
  loading,
  onRefresh,
  onStatusChange,
  onDelete,
  onDispatch,
  onRegisterFix,
  fixCatalog,
}: Props) {
  const [expanded, setExpanded] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [fixEditing, setFixEditing] = useState<number | null>(null);
  const [fixForm, setFixForm] = useState<FixFormState>({ plan: "", owner: "", commit: "", items: [] });

  const catalogMap = useMemo(() => {
    const map: Record<string, SimFixCatalogItem> = {};
    for (const f of fixCatalog) map[f.key] = f;
    return map;
  }, [fixCatalog]);

  const handleDispatch = async (id: number) => {
    setBusyId(id);
    try {
      await onDispatch(id);
      setExpanded(id);
    } finally {
      setBusyId(null);
    }
  };

  const openFixForm = (issue: SimIssue) => {
    const failedKeys = (issue.sim_result?.checks || [])
      .filter((c) => c.status === "fail" && c.fix_key)
      .map((c) => c.fix_key as string);
    setFixForm({
      plan: issue.fix_plan || "",
      owner: issue.fix_owner || "",
      commit: issue.fix_commit || "",
      items: issue.fix_items?.length ? issue.fix_items : failedKeys,
    });
    setFixEditing(issue.id);
  };

  const toggleFixItem = (key: string) => {
    setFixForm((prev) => ({
      ...prev,
      items: prev.items.includes(key) ? prev.items.filter((k) => k !== key) : [...prev.items, key],
    }));
  };

  const handleSubmitFix = async (id: number) => {
    if (!fixForm.plan.trim()) return;
    setBusyId(id);
    try {
      await onRegisterFix(id, {
        fix_plan: fixForm.plan.trim(),
        fix_owner: fixForm.owner.trim(),
        fix_commit: fixForm.commit.trim(),
        fix_items: fixForm.items,
      });
      setFixEditing(null);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-cockpit-700 px-3 py-2">
        <span className="text-[11px] text-slate-400">共 {issues.length} 条数据闭环工单</span>
        <button
          type="button"
          onClick={onRefresh}
          className="flex items-center gap-1 rounded border border-cockpit-600 px-2 py-1 text-[11px] text-slate-300 hover:border-accent/40 hover:text-accent"
        >
          <RefreshCw size={11} className={loading ? "animate-spin" : ""} />
          刷新
        </button>
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {issues.length === 0 && (
          <div className="flex flex-col items-center px-4 py-12 text-center">
            <Bug size={24} className="mb-3 text-slate-700" />
            <p className="text-[12px] leading-relaxed text-slate-500">
              暂无工单
              <br />
              让 Agent 调用 create_sim_issue 创建仿真回归 / 数据补采 / 规范修订 / 模型训练工单
            </p>
          </div>
        )}

        {issues.map((issue) => {
          const issueType = issue.issue_type || "sim_regression";
          const isSim = issueType === "sim_regression";
          const simStatus = issue.sim_status || "idle";
          const result = issue.sim_result || {};
          const checks = result.checks || [];
          const comparison = result.comparison;
          const isOpen = expanded === issue.id;
          const hasResult = simStatus !== "idle" || checks.length > 0 || !!result.error;
          const failedKeysNow = checks.filter((c) => c.status === "fail" && c.fix_key).map((c) => c.fix_key as string);
          const pendingFixKeys = issue.fix_items?.length ? issue.fix_items : failedKeysNow;
          const canFix = failedKeysNow.length > 0 && !!result.checks?.length;
          const canRetest = (issue.fix_items?.length || 0) > 0;
          const editing = fixEditing === issue.id;
          const history = issue.retest_history || [];

          return (
            <div key={issue.id} className="rounded-xl border border-cockpit-700 bg-cockpit-850 p-3">
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                  <span
                    className={`whitespace-nowrap rounded border px-1.5 py-0.5 text-[10px] font-medium ${ISSUE_TYPE_STYLE[issueType] || ISSUE_TYPE_STYLE.sim_regression}`}
                  >
                    {ISSUE_TYPE_LABEL[issueType] || issueType}
                  </span>
                  <span className={`whitespace-nowrap rounded border px-1.5 py-0.5 text-[10px] font-semibold ${PRIORITY_STYLE[issue.priority] || PRIORITY_STYLE.P3}`}>
                    {issue.priority}
                  </span>
                  <span className={`whitespace-nowrap rounded border px-1.5 py-0.5 text-[10px] ${MODULE_STYLE[issue.module] || "border-cockpit-600 bg-cockpit-800 text-slate-300"}`}>
                    {issue.module}
                  </span>
                  {isSim && (
                    <span className={`whitespace-nowrap rounded border px-1.5 py-0.5 text-[10px] ${SIM_STATUS_STYLE[simStatus] || SIM_STATUS_STYLE.idle}`}>
                      {SIM_STATUS_LABEL[simStatus] || simStatus}
                    </span>
                  )}
                  {isSim && result.mode === "retest" && (
                    <span className="whitespace-nowrap rounded border border-accent/30 bg-accent/10 px-1.5 py-0.5 text-[10px] text-accent">
                      复测 R{result.round}
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => onDelete(issue.id)}
                  className="shrink-0 rounded p-1 text-slate-600 hover:bg-danger/15 hover:text-danger"
                  title="删除工单"
                >
                  <Trash2 size={12} />
                </button>
              </div>

              <div className="mb-1 text-[12px] font-medium leading-snug text-slate-100">{issue.title}</div>
              {issue.assignee && (
                <div className="mb-1 text-[10px] text-slate-500">
                  指派对象：<span className="text-slate-300">{issue.assignee}</span>
                </div>
              )}
              <div className="mb-2 flex flex-wrap gap-1">
                {issue.scenario_tags.map((t) => (
                  <span key={t} className="rounded bg-cockpit-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                    {t}
                  </span>
                ))}
              </div>
              {issue.description && (
                <p className="mb-2 line-clamp-3 text-[11px] leading-relaxed text-slate-500">{issue.description}</p>
              )}

              {hasResult && isSim && (
                <div className="mb-2 rounded-lg border border-cockpit-700 bg-cockpit-900/70 p-2">
                  <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5">
                    <span className="text-[10px] text-slate-400">
                      {issue.sim_provider === "remote" ? "外部仿真平台" : "内置回放校验"}
                      {issue.sim_task_id ? ` · ${issue.sim_task_id}` : ""}
                    </span>
                    {result.risk_score !== undefined && (
                      <span className="shrink-0 whitespace-nowrap text-[10px] font-semibold text-slate-200">
                        {comparison?.risk_score_before !== undefined && comparison.risk_score_before !== result.risk_score && (
                          <span className="mr-1 text-slate-500">{comparison.risk_score_before} → </span>
                        )}
                        风险分 {result.risk_score}/100
                      </span>
                    )}
                  </div>

                  {/* 复测对比：基线 → 复测 逐项变化 */}
                  {comparison && comparison.items?.length > 0 && (
                    <div className="mt-1.5 rounded border border-accent/25 bg-accent/5 p-1.5">
                      <div className="mb-1 flex flex-wrap items-center justify-between gap-1 text-[10px]">
                        <span className="font-medium text-accent">
                          复测对比（基线 vs 第 {result.round} 轮）
                        </span>
                        <span className="text-slate-400">
                          ✓改善 {comparison.improved_count} · ✗回退 {comparison.regressed_count}
                        </span>
                      </div>
                      <div className="space-y-0.5">
                        {comparison.items.map((it) => (
                          <div key={it.name} className="flex items-start gap-1 text-[10px] leading-snug">
                            <span
                              className={`shrink-0 font-semibold ${
                                it.change === "improved"
                                  ? "text-ok"
                                  : it.change === "regressed"
                                    ? "text-danger"
                                    : "text-slate-500"
                              }`}
                            >
                              {it.change === "improved" ? "↑" : it.change === "regressed" ? "↓" : "·"}
                            </span>
                            <span className="min-w-0 flex-1 break-words text-slate-400">
                              {it.name}
                              <span className="ml-1 font-mono">
                                {it.baseline_status === "pass" ? "✓" : "✗"} → {it.retest_status === "pass" ? "✓" : "✗"}
                              </span>
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {checks.length > 0 && (
                    <div className="mt-1.5 space-y-1">
                      {checks.map((c) => (
                        <div key={c.name} className="flex items-start gap-1.5 text-[10px] leading-relaxed">
                          <span className={`shrink-0 ${c.status === "pass" ? "text-ok" : "text-danger"}`}>
                            {c.status === "pass" ? "✓" : "✗"}
                          </span>
                          <span className="min-w-0 flex-1 break-words">
                            <span className="text-slate-300">{c.name}</span>
                            <span className="text-slate-500"> · {c.detail}</span>
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                  {result.error && <div className="mt-1 text-[10px] text-warn">下发异常：{result.error}</div>}
                  {result.engine && (
                    <div className="mt-1.5 text-[10px] text-slate-600">引擎：{result.engine}</div>
                  )}
                  {result.disclaimer && (
                    <div className="mt-1 text-[10px] leading-relaxed text-slate-600">{result.disclaimer}</div>
                  )}
                  {issue.sim_log && (
                    <>
                      <button
                        type="button"
                        onClick={() => setExpanded(isOpen ? null : issue.id)}
                        className="mt-1.5 flex items-center gap-1 text-[10px] text-slate-500 hover:text-accent"
                      >
                        {isOpen ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                        执行日志
                      </button>
                      {isOpen && (
                        <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap rounded bg-cockpit-950 p-2 text-[10px] leading-relaxed text-slate-500">
                          {issue.sim_log}
                        </pre>
                      )}
                    </>
                  )}
                </div>
              )}

              {/* 修复登记记录 */}
              {issue.fix_plan && (
                <div className="mb-2 rounded-lg border border-warn/25 bg-warn/5 p-2">
                  <div className="mb-1 flex items-center justify-between gap-2 text-[10px]">
                    <span className="font-medium text-warn">修复登记</span>
                    <span className="text-slate-500">{formatTime(issue.fix_registered_at || "")}</span>
                  </div>
                  <p className="whitespace-pre-wrap text-[10px] leading-relaxed text-slate-300">{issue.fix_plan}</p>
                  <div className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[10px] text-slate-500">
                    {issue.fix_owner && <span>负责人：{issue.fix_owner}</span>}
                    {issue.fix_commit && <span className="font-mono">提交：{issue.fix_commit}</span>}
                    {canRetest && <span>待验证修复项：{issue.fix_items.length} 项</span>}
                  </div>
                  {pendingFixKeys.length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {pendingFixKeys.map((k) => (
                        <span key={k} className="rounded bg-cockpit-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                          {catalogMap[k]?.label || k}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* 复测历史 */}
              {history.length > 0 && (
                <div className="mb-2 space-y-0.5 rounded-lg border border-cockpit-700 bg-cockpit-900/50 p-1.5">
                  <div className="text-[10px] font-medium text-slate-400">复测记录</div>
                  {history.map((h) => (
                    <div key={h.round} className="flex items-center justify-between gap-2 text-[10px] text-slate-500">
                      <span className="truncate font-mono">
                        R{h.round} · {h.verdict === "passed" ? "通过" : "未通过"} · 风险分 {h.risk_score}
                      </span>
                      <span className="shrink-0 whitespace-nowrap">{h.at}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* 修复登记表单 */}
              {editing && (
                <div className="mb-2 space-y-1.5 rounded-lg border border-accent/25 bg-cockpit-900/70 p-2">
                  <div className="text-[10px] font-medium text-accent">登记修复方案</div>
                  <textarea
                    value={fixForm.plan}
                    onChange={(e) => setFixForm((p) => ({ ...p, plan: e.target.value }))}
                    rows={2}
                    placeholder="必填：例如 提升夜间 VRU 检测置信度阈值并优化 AEB 制动时机"
                    className="w-full resize-none rounded border border-cockpit-600 bg-cockpit-950 px-2 py-1 text-[11px] text-slate-200 placeholder:text-slate-600 focus:border-accent/50 focus:outline-none"
                  />
                  <div className="flex gap-1.5">
                    <input
                      value={fixForm.owner}
                      onChange={(e) => setFixForm((p) => ({ ...p, owner: e.target.value }))}
                      placeholder="负责人（可选）"
                      className="min-w-0 flex-1 rounded border border-cockpit-600 bg-cockpit-950 px-2 py-1 text-[10px] text-slate-200 placeholder:text-slate-600 focus:border-accent/50 focus:outline-none"
                    />
                    <input
                      value={fixForm.commit}
                      onChange={(e) => setFixForm((p) => ({ ...p, commit: e.target.value }))}
                      placeholder="提交号 / 版本（可选）"
                      className="min-w-0 flex-1 rounded border border-cockpit-600 bg-cockpit-950 px-2 py-1 text-[10px] text-slate-200 placeholder:text-slate-600 focus:border-accent/50 focus:outline-none"
                    />
                  </div>
                  <div className="space-y-0.5">
                    <div className="text-[10px] text-slate-500">选择要验证的修复项（将逐项消除对应未通过断言）</div>
                    {fixCatalog.map((f) => {
                      const relevant = failedKeysNow.includes(f.key);
                      const checked = fixForm.items.includes(f.key);
                      return (
                        <label
                          key={f.key}
                          className={`flex cursor-pointer items-start gap-1.5 rounded px-1 py-0.5 text-[10px] leading-snug ${
                            relevant ? "text-slate-300" : "text-slate-600"
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleFixItem(f.key)}
                            className="mt-0.5 h-3 w-3 shrink-0 accent-cyan-400"
                          />
                          <span className="min-w-0 flex-1 break-words">
                            {f.label}
                            <span className="text-slate-600"> · {f.module}</span>
                            {!relevant && <span className="text-slate-700">（当前无对应断言）</span>}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                  <div className="flex items-center justify-end gap-1">
                    <button
                      type="button"
                      onClick={() => setFixEditing(null)}
                      className="rounded border border-cockpit-600 px-2 py-1 text-[10px] text-slate-400 hover:text-slate-200"
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      disabled={!fixForm.plan.trim() || fixForm.items.length === 0 || busyId === issue.id}
                      onClick={() => handleSubmitFix(issue.id)}
                      className="rounded border border-accent/40 bg-accent/10 px-2 py-1 text-[10px] text-accent hover:bg-accent/20 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      保存修复登记
                    </button>
                  </div>
                </div>
              )}

              <div className="border-t border-cockpit-700 pt-2">
                <div className="mb-1.5 flex items-center justify-between gap-2 text-[10px] text-slate-600">
                  <span className="truncate font-mono">
                    #{issue.id} · {issue.trip_id}
                  </span>
                  <span className="shrink-0 whitespace-nowrap">
                    {STATUS_LABEL[issue.status] || issue.status} · {formatTime(issue.created_at)}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                  {isSim && (
                    <button
                      type="button"
                      disabled={busyId === issue.id}
                      onClick={() => handleDispatch(issue.id)}
                      className="flex shrink-0 items-center gap-1 whitespace-nowrap rounded border border-accent/30 px-2 py-1 text-[10px] text-accent hover:bg-accent/10 disabled:opacity-50"
                      title={canRetest ? "带修复项重新回放并与基线对比" : "下发仿真回放任务并回写结果"}
                    >
                      <FlaskConical size={10} className={busyId === issue.id ? "animate-pulse" : ""} />
                      {busyId === issue.id ? "仿真中…" : canRetest ? "复测验证" : "运行仿真"}
                    </button>
                  )}
                  {isSim && canFix && !editing && (
                    <button
                      type="button"
                      onClick={() => openFixForm(issue)}
                      className="flex shrink-0 items-center gap-1 whitespace-nowrap rounded border border-warn/30 px-2 py-1 text-[10px] text-warn hover:bg-warn/10"
                      title="登记修复方案与修复项"
                    >
                      <Wrench size={10} />
                      {issue.fix_plan ? "修改修复" : "登记修复"}
                    </button>
                  )}
                  {(STATUS_FLOW[issue.status] || []).map((next) => (
                    <button
                      key={next}
                      type="button"
                      onClick={() => onStatusChange(issue.id, next)}
                      className="shrink-0 whitespace-nowrap rounded border border-cockpit-600 px-2 py-1 text-[10px] text-slate-400 hover:border-accent/40 hover:text-accent"
                      title={`流转为 ${STATUS_LABEL[next] || next}`}
                    >
                      → {STATUS_LABEL[next] || next}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
