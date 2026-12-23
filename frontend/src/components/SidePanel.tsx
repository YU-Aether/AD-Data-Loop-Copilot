// 右侧边栏：Trace 监控 / 仿真工单 双 Tab
import { Activity, Bug } from "lucide-react";
import type { ChatMessage, SimFixCatalogItem, SimIssue, TraceSummary } from "../types";
import TracePanel from "./TracePanel";
import SimIssuePanel from "./SimIssuePanel";

interface Props {
  tab: "trace" | "issues";
  onTabChange: (tab: "trace" | "issues") => void;
  messages: ChatMessage[];
  activeTrace: TraceSummary | null;
  issues: SimIssue[];
  issuesLoading: boolean;
  onRefreshIssues: () => void;
  onStatusChange: (id: number, status: string) => void;
  onDeleteIssue: (id: number) => void;
  onDispatchIssue: (id: number) => Promise<void> | void;
  onRegisterFix: (
    id: number,
    payload: { fix_plan: string; fix_owner?: string; fix_commit?: string; fix_items?: string[] }
  ) => Promise<void> | void;
  fixCatalog: SimFixCatalogItem[];
}

export default function SidePanel({
  tab,
  onTabChange,
  messages,
  activeTrace,
  issues,
  issuesLoading,
  onRefreshIssues,
  onStatusChange,
  onDeleteIssue,
  onDispatchIssue,
  onRegisterFix,
  fixCatalog,
}: Props) {
  return (
    <aside className="flex w-80 shrink-0 flex-col border-l border-cockpit-700 bg-cockpit-900">
      <div className="flex shrink-0 border-b border-cockpit-700">
        <button
          type="button"
          onClick={() => onTabChange("trace")}
          className={`flex flex-1 items-center justify-center gap-1.5 border-b-2 px-3 py-3 text-[12px] font-medium transition-colors ${
            tab === "trace"
              ? "border-accent text-accent"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <Activity size={14} />
          Trace 监控
        </button>
        <button
          type="button"
          onClick={() => onTabChange("issues")}
          className={`flex flex-1 items-center justify-center gap-1.5 border-b-2 px-3 py-3 text-[12px] font-medium transition-colors ${
            tab === "issues"
              ? "border-accent text-accent"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <Bug size={14} />
          仿真工单
          {issues.length > 0 && (
            <span className="rounded-full bg-accent/20 px-1.5 py-0.5 text-[10px] text-accent">{issues.length}</span>
          )}
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === "trace" ? (
          <TracePanel messages={messages} activeTrace={activeTrace} />
        ) : (
          <SimIssuePanel
            issues={issues}
            loading={issuesLoading}
            onRefresh={onRefreshIssues}
            onStatusChange={onStatusChange}
            onDelete={onDeleteIssue}
            onDispatch={onDispatchIssue}
            onRegisterFix={onRegisterFix}
            fixCatalog={fixCatalog}
          />
        )}
      </div>
    </aside>
  );
}
