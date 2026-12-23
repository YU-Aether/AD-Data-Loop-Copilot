// 应用根组件：三栏座舱布局 + SSE 流式对话编排 + 全局状态
import { useCallback, useEffect, useRef, useState } from "react";
import type {
  ChartPayload,
  ChatMessage,
  DocumentItem,
  LLMConfig,
  RagHit,
  SessionItem,
  SimFixCatalogItem,
  SimIssue,
  TimelineStep,
  TraceItem,
  TraceSummary,
} from "./types";
import { api, streamChat } from "./lib/api";
import Sidebar from "./components/Sidebar";
import ChatPanel from "./components/ChatPanel";
import SidePanel from "./components/SidePanel";
import SettingsModal from "./components/SettingsModal";
import KnowledgeModal from "./components/KnowledgeModal";

const CONFIG_KEY = "ad_dataloop_llm_config";

const DEFAULT_CONFIG: LLMConfig = {
  base_url: "https://api.openai.com/v1",
  api_key: "",
  model: "gpt-4o-mini",
  demo_mode: true,
};

function loadConfig(): LLMConfig {
  try {
    const raw = localStorage.getItem(CONFIG_KEY);
    if (!raw) return DEFAULT_CONFIG;
    const parsed = JSON.parse(raw);
    return { ...DEFAULT_CONFIG, ...parsed };
  } catch {
    return DEFAULT_CONFIG;
  }
}

function uid(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

// 从 Trace 历史事件重建时间线与图表（切换历史会话时使用）
function buildFromTrace(trace: TraceItem): { timeline: TimelineStep[]; charts: ChartPayload[] } {
  const timeline: TimelineStep[] = [];
  const charts: ChartPayload[] = [];
  for (const ev of trace.events || []) {
    const d: any = ev.data || {};
    if (ev.event === "thought") {
      timeline.push({ kind: "thought", step: d.step ?? 0, content: d.content || "" });
    } else if (ev.event === "tool_call") {
      timeline.push({
        kind: "tool_call",
        step: d.step ?? 0,
        call_id: d.call_id,
        tool: d.tool,
        arguments: d.arguments,
        summary: d.summary,
      });
    } else if (ev.event === "tool_result") {
      timeline.push({
        kind: "tool_result",
        step: d.step ?? 0,
        call_id: d.call_id,
        tool: d.tool,
        ok: d.ok,
        latency_ms: d.latency_ms,
        observation: d.observation,
        error: d.error,
      });
    } else if (ev.event === "rag_hit") {
      timeline.push({
        kind: "rag_hit",
        step: d.step ?? 0,
        call_id: d.call_id,
        query: d.query,
        hits: (d.hits || []) as RagHit[],
      });
    } else if (ev.event === "chart") {
      charts.push(d as ChartPayload);
    }
  }
  return { timeline, charts };
}

function traceToSummary(trace: TraceItem): TraceSummary {
  return {
    trace_id: trace.id,
    mode: trace.mode,
    model: trace.model,
    steps: trace.steps,
    tool_calls: trace.tool_calls,
    tokens: {
      prompt: trace.prompt_tokens,
      completion: trace.completion_tokens,
      total: trace.total_tokens,
    },
    elapsed_ms: trace.elapsed_ms,
    finish_reason: "stop",
  };
}

export default function App() {
  const [config, setConfig] = useState<LLMConfig>(loadConfig);
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [activeTrace, setActiveTrace] = useState<TraceSummary | null>(null);

  const [panelTab, setPanelTab] = useState<"trace" | "issues">("trace");
  const [issues, setIssues] = useState<SimIssue[]>([]);
  const [issuesLoading, setIssuesLoading] = useState(false);
  const [fixCatalog, setFixCatalog] = useState<SimFixCatalogItem[]>([]);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [knowledgeOpen, setKnowledgeOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const toastTimer = useRef<number | null>(null);

  const showToast = useCallback((text: string) => {
    setToast(text);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 4000);
  }, []);

  const refreshSessions = useCallback(async () => {
    try {
      const list = await api.listSessions();
      setSessions(list);
    } catch (err: any) {
      showToast(`会话列表加载失败：${err?.message || err}`);
    }
  }, [showToast]);

  const refreshIssues = useCallback(async () => {
    setIssuesLoading(true);
    try {
      const list = await api.listSimIssues();
      setIssues(list);
    } catch (err: any) {
      showToast(`工单列表加载失败：${err?.message || err}`);
    } finally {
      setIssuesLoading(false);
    }
  }, [showToast]);

  const refreshDocuments = useCallback(async () => {
    try {
      const list = await api.listDocuments();
      setDocuments(list);
    } catch (err: any) {
      showToast(`知识库加载失败：${err?.message || err}`);
    }
  }, [showToast]);

  const refreshFixCatalog = useCallback(async () => {
    try {
      const info = await api.getSimPlatformStatus();
      setFixCatalog(info.fix_catalog || []);
    } catch {
      // 修复项目录加载失败不影响其它功能
    }
  }, []);

  useEffect(() => {
    refreshSessions();
    refreshIssues();
    refreshDocuments();
    refreshFixCatalog();
    return () => {
      if (toastTimer.current) window.clearTimeout(toastTimer.current);
      abortRef.current?.abort();
    };
  }, [refreshSessions, refreshIssues, refreshDocuments, refreshFixCatalog]);

  const handleSaveConfig = (next: LLMConfig) => {
    setConfig(next);
    try {
      localStorage.setItem(CONFIG_KEY, JSON.stringify(next));
    } catch {
      // localStorage 不可用时仅保留内存配置
    }
    showToast(next.demo_mode || !next.api_key.trim() ? "已保存：Demo Mock 模式" : `已保存：${next.model}`);
  };

  const updateMessage = useCallback((id: string, updater: (m: ChatMessage) => ChatMessage) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? updater(m) : m)));
  }, []);

  const handleNew = () => {
    if (streaming) return;
    setActiveSessionId(null);
    setMessages([]);
    setActiveTrace(null);
    setPanelTab("trace");
  };

  const handleSelectSession = async (id: string) => {
    if (streaming || id === activeSessionId) return;
    try {
      const detail = await api.getSession(id);
      const base: ChatMessage[] = detail.messages.map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        timeline: [],
        charts: [],
        status: "done",
      }));
      // 拉取每个助手消息对应的 Trace，重建时间线、图表与指标
      const hydrated = await Promise.all(
        detail.messages.map(async (m, idx) => {
          const msg = base[idx];
          if (m.role !== "assistant" || !m.trace_id) return msg;
          try {
            const trace = await api.getTrace(m.trace_id);
            const { timeline, charts } = buildFromTrace(trace);
            return { ...msg, timeline, charts, trace: traceToSummary(trace) };
          } catch {
            return msg;
          }
        })
      );
      setActiveSessionId(detail.id);
      setMessages(hydrated);
      const lastTrace = [...hydrated].reverse().find((m) => m.trace)?.trace || null;
      setActiveTrace(lastTrace);
    } catch (err: any) {
      showToast(`会话加载失败：${err?.message || err}`);
    }
  };

  const handleDeleteSession = async (id: string) => {
    if (streaming && id === activeSessionId) return;
    try {
      await api.deleteSession(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
      if (id === activeSessionId) {
        setActiveSessionId(null);
        setMessages([]);
        setActiveTrace(null);
      }
    } catch (err: any) {
      showToast(`删除失败：${err?.message || err}`);
    }
  };

  const handleSend = async (text: string) => {
    if (streaming) return;
    const userMsg: ChatMessage = {
      id: uid("u"),
      role: "user",
      content: text,
      timeline: [],
      charts: [],
      status: "done",
    };
    const assistantId = uid("a");
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      timeline: [],
      charts: [],
      status: "streaming",
      sessionId: activeSessionId || undefined,
    };
    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setStreaming(true);
    setActiveTrace(null);

    const controller = new AbortController();
    abortRef.current = controller;

    let metaInfo: { trace_id: string; mode: string; model: string } | null = null;
    let finished = false;
    let aborted = false;
    const startTs = performance.now();

    try {
      await streamChat({
        sessionId: activeSessionId,
        message: text,
        config,
        signal: controller.signal,
        callbacks: {
          onMeta: (data) => {
            metaInfo = { trace_id: data.trace_id, mode: data.mode, model: data.model };
            if (data.session_id) {
              setActiveSessionId(data.session_id);
              updateMessage(assistantId, (m) => ({ ...m, sessionId: data.session_id }));
            }
          },
          onError: (msg) => {
            updateMessage(assistantId, (m) => ({ ...m, error: msg, status: "error" }));
          },
          onAbort: () => {
            aborted = true;
            updateMessage(assistantId, (m) => ({ ...m, status: "aborted" }));
          },
          onEvent: (event, data) => {
            if (event === "thought") {
              updateMessage(assistantId, (m) => ({
                ...m,
                timeline: [...m.timeline, { kind: "thought", step: data.step ?? 0, content: data.content || "" }],
              }));
            } else if (event === "tool_call") {
              updateMessage(assistantId, (m) => ({
                ...m,
                timeline: [
                  ...m.timeline,
                  {
                    kind: "tool_call",
                    step: data.step ?? 0,
                    call_id: data.call_id,
                    tool: data.tool,
                    arguments: data.arguments,
                    summary: data.summary,
                  },
                ],
              }));
            } else if (event === "tool_result") {
              updateMessage(assistantId, (m) => ({
                ...m,
                timeline: [
                  ...m.timeline,
                  {
                    kind: "tool_result",
                    step: data.step ?? 0,
                    call_id: data.call_id,
                    tool: data.tool,
                    ok: data.ok,
                    latency_ms: data.latency_ms,
                    observation: data.observation,
                    error: data.error,
                  },
                ],
              }));
            } else if (event === "rag_hit") {
              updateMessage(assistantId, (m) => ({
                ...m,
                timeline: [
                  ...m.timeline,
                  {
                    kind: "rag_hit",
                    step: data.step ?? 0,
                    call_id: data.call_id,
                    query: data.query,
                    hits: (data.hits || []) as RagHit[],
                  },
                ],
              }));
            } else if (event === "chart") {
              updateMessage(assistantId, (m) => ({
                ...m,
                charts: [...m.charts, data as ChartPayload],
              }));
            } else if (event === "sim_issue_created") {
              setPanelTab("issues");
              refreshIssues();
              showToast(`已创建仿真工单：${data.issue?.title || `#${data.issue?.id}`}`);
            } else if (event === "token") {
              const delta = String(data.delta ?? "");
              if (delta) {
                updateMessage(assistantId, (m) => ({ ...m, content: m.content + delta }));
              }
            } else if (event === "done") {
              finished = true;
              const summary: TraceSummary = {
                trace_id: data.trace_id || metaInfo?.trace_id || "",
                mode: metaInfo?.mode || (config.demo_mode || !config.api_key.trim() ? "mock" : "live"),
                model: metaInfo?.model || config.model,
                steps: data.steps ?? 0,
                tool_calls: data.tool_calls ?? 0,
                tokens: data.tokens || { prompt: 0, completion: 0, total: 0 },
                elapsed_ms: data.elapsed_ms ?? Math.round(performance.now() - startTs),
                finish_reason: data.finish_reason || "stop",
              };
              setActiveTrace(summary);
              updateMessage(assistantId, (m) => ({
                ...m,
                status: m.status === "error" ? "error" : "done",
                trace: summary,
              }));
            }
          },
        },
      });

      if (!finished && !aborted) {
        const elapsed = Math.round(performance.now() - startTs);
        updateMessage(assistantId, (m) => {
          if (m.status !== "streaming") return m;
          const summary: TraceSummary = {
            trace_id: metaInfo?.trace_id || "",
            mode: metaInfo?.mode || "mock",
            model: metaInfo?.model || config.model,
            steps: 0,
            tool_calls: m.timeline.filter((s) => s.kind === "tool_call").length,
            tokens: { prompt: 0, completion: 0, total: 0 },
            elapsed_ms: elapsed,
            finish_reason: "interrupted",
          };
          setActiveTrace(summary);
          return { ...m, status: "done", trace: summary };
        });
      }
    } catch (err: any) {
      if (err?.name !== "AbortError") {
        updateMessage(assistantId, (m) => ({
          ...m,
          status: "error",
          error: `流式连接异常：${err?.message || err}。请检查后端服务（http://localhost:8000）是否已启动。`,
        }));
      } else {
        aborted = true;
        updateMessage(assistantId, (m) => ({ ...m, status: "aborted" }));
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      refreshSessions();
      refreshIssues();
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
  };

  const handleIssueStatus = async (id: number, status: string) => {
    try {
      const updated = await api.updateSimIssueStatus(id, status);
      setIssues((prev) => prev.map((it) => (it.id === id ? updated : it)));
    } catch (err: any) {
      showToast(`状态更新失败：${err?.message || err}`);
    }
  };

  const handleIssueDelete = async (id: number) => {
    try {
      await api.deleteSimIssue(id);
      setIssues((prev) => prev.filter((it) => it.id !== id));
    } catch (err: any) {
      showToast(`删除工单失败：${err?.message || err}`);
    }
  };

  const handleIssueDispatch = async (id: number) => {
    try {
      const updated = await api.dispatchSimIssue(id);
      setIssues((prev) => prev.map((it) => (it.id === id ? updated : it)));
      const simStatus = updated.sim_status;
      const result = updated.sim_result || {};
      if (result.mode === "retest") {
        const cmp = result.comparison;
        showToast(
          simStatus === "passed"
            ? `工单 #${id} 第 ${result.round} 轮复测通过，全部断言已消除，已标记为已解决`
            : `工单 #${id} 第 ${result.round} 轮复测仍未通过${cmp ? `（改善 ${cmp.improved_count} 项 / 回退 ${cmp.regressed_count} 项）` : ""}`
        );
        return;
      }
      showToast(
        simStatus === "passed"
          ? `工单 #${id} 仿真通过，已标记为已解决`
          : simStatus === "failed"
            ? `工单 #${id} 仿真未通过，请登记修复后复测`
            : `工单 #${id} 仿真状态：${simStatus}`
      );
    } catch (err: any) {
      showToast(`仿真下发失败：${err?.message || err}`);
    }
  };

  const handleIssueFix = async (
    id: number,
    payload: { fix_plan: string; fix_owner?: string; fix_commit?: string; fix_items?: string[] }
  ) => {
    const updated = await api.registerSimFix(id, payload);
    setIssues((prev) => prev.map((it) => (it.id === id ? updated : it)));
    showToast(`工单 #${id} 已登记修复，点击「复测验证」重新回放对比基线`);
  };

  const activeTitle = sessions.find((s) => s.id === activeSessionId)?.title || "新对话";

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-cockpit-950 text-slate-200">
      <Sidebar
        sessions={sessions}
        activeSessionId={activeSessionId}
        onSelect={handleSelectSession}
        onNew={handleNew}
        onDelete={handleDeleteSession}
        onOpenKnowledge={() => setKnowledgeOpen(true)}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      <ChatPanel
        title={activeTitle}
        messages={messages}
        config={config}
        streaming={streaming}
        onSend={handleSend}
        onStop={handleStop}
        onOpenSettings={() => setSettingsOpen(true)}
        onClearMessages={handleNew}
      />

      <SidePanel
        tab={panelTab}
        onTabChange={setPanelTab}
        messages={messages}
        activeTrace={activeTrace}
        issues={issues}
        issuesLoading={issuesLoading}
        onRefreshIssues={refreshIssues}
        onStatusChange={handleIssueStatus}
        onDeleteIssue={handleIssueDelete}
        onDispatchIssue={handleIssueDispatch}
        onRegisterFix={handleIssueFix}
        fixCatalog={fixCatalog}
      />

      <SettingsModal
        open={settingsOpen}
        config={config}
        onSave={handleSaveConfig}
        onClose={() => setSettingsOpen(false)}
      />

      <KnowledgeModal
        open={knowledgeOpen}
        documents={documents}
        onClose={() => setKnowledgeOpen(false)}
        onChanged={refreshDocuments}
      />

      {toast && (
        <div className="fixed bottom-5 left-1/2 z-[60] -translate-x-1/2 rounded-lg border border-accent/40 bg-cockpit-800 px-4 py-2 text-[12px] text-slate-100 shadow-xl">
          {toast}
        </div>
      )}
    </div>
  );
}
