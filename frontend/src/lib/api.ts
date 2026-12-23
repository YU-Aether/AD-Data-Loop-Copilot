// REST API 封装
import type {
  DocumentItem,
  LLMConfig,
  SessionDetail,
  SessionItem,
  SimIssue,
  TraceItem,
} from "../types";

const API_BASE = (import.meta as any).env?.VITE_API_BASE || "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data?.detail) detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      // 忽略解析失败
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<{ status: string }>("/api/health"),

  // 会话
  listSessions: () => request<SessionItem[]>("/api/sessions"),
  createSession: () => request<SessionItem>("/api/sessions", { method: "POST" }),
  getSession: (id: string) => request<SessionDetail>(`/api/sessions/${id}`),
  deleteSession: (id: string) => request<{ ok: boolean }>(`/api/sessions/${id}`, { method: "DELETE" }),

  // 工单
  listSimIssues: () => request<SimIssue[]>("/api/sim-issues"),
  updateSimIssueStatus: (id: number, status: string) =>
    request<SimIssue>(`/api/sim-issues/${id}?status=${encodeURIComponent(status)}`, { method: "PATCH" }),
  dispatchSimIssue: (id: number) =>
    request<SimIssue>(`/api/sim-issues/${id}/dispatch`, { method: "POST" }),
  registerSimFix: (id: number, payload: { fix_plan: string; fix_owner?: string; fix_commit?: string; fix_items?: string[] }) =>
    request<SimIssue>(`/api/sim-issues/${id}/fix`, { method: "POST", body: JSON.stringify(payload) }),
  getSimPlatformStatus: () =>
    request<{
      remote_configured: boolean;
      platform_url: string;
      fallback: string;
      fix_catalog?: import("../types").SimFixCatalogItem[];
      issue_types?: import("../types").SimIssueTypeInfo[];
    }>("/api/sim-issues/platform/status"),
  listSimIssueTypes: () =>
    request<{ types: import("../types").SimIssueTypeInfo[] }>("/api/sim-issues/types"),
  deleteSimIssue: (id: number) => request<{ ok: boolean }>(`/api/sim-issues/${id}`, { method: "DELETE" }),

  // 知识库
  listDocuments: () => request<DocumentItem[]>("/api/knowledge/documents"),
  uploadDocument: (file: File, title: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("title", title);
    return request<DocumentItem>("/api/knowledge/upload", { method: "POST", body: form });
  },
  deleteDocument: (id: number) => request<{ ok: boolean }>(`/api/knowledge/documents/${id}`, { method: "DELETE" }),
  searchKnowledge: (query: string, top_k = 3) =>
    request<{ query: string; hit_count: number; hits: any[] }>("/api/knowledge/search", {
      method: "POST",
      body: JSON.stringify({ query, top_k }),
    }),

  // Trace
  listTraces: (sessionId?: string) =>
    request<TraceItem[]>(`/api/traces${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ""}`),
  getTrace: (traceId: string) => request<TraceItem>(`/api/traces/${traceId}`),
};

export interface ChatStreamCallbacks {
  onMeta?: (data: any) => void;
  onEvent?: (event: string, data: any) => void;
  onError?: (message: string) => void;
  onAbort?: () => void;
}

export interface ChatStreamOptions {
  sessionId?: string | null;
  message: string;
  config: LLMConfig;
  signal?: AbortSignal;
  callbacks: ChatStreamCallbacks;
}

/**
 * 通过 fetch + ReadableStream 解析 SSE 事件流。
 * 按空行分帧，解析 event: / data: 行。
 */
export async function streamChat(options: ChatStreamOptions): Promise<void> {
  const { sessionId, message, config, signal, callbacks } = options;
  const res = await fetch(`${API_BASE}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ session_id: sessionId || null, message, config }),
    signal,
  });

  if (!res.ok || !res.body) {
    let detail = `请求失败：${res.status}`;
    try {
      const text = await res.text();
      if (text) detail = text.slice(0, 300);
    } catch {
      // 忽略
    }
    throw new Error(detail);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const dispatch = (rawBlock: string) => {
    const lines = rawBlock.split("\n");
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) return;
    const rawData = dataLines.join("\n");
    let parsed: any = rawData;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      // 非 JSON 数据原样传递
    }
    if (eventName === "meta" && callbacks.onMeta) callbacks.onMeta(parsed);
    if (eventName === "error" && callbacks.onError) {
      callbacks.onError(typeof parsed === "string" ? parsed : parsed.message || "未知错误");
    }
    callbacks.onEvent?.(eventName, parsed);
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      // 兼容 \r\n 后直接在 buffer 上消费完整帧，剩余片段留在 buffer 等待下一块数据
      buffer = buffer.replace(/\r\n/g, "\n");
      let sepIndex = buffer.indexOf("\n\n");
      while (sepIndex !== -1) {
        const block = buffer.slice(0, sepIndex);
        buffer = buffer.slice(sepIndex + 2);
        if (block.trim()) dispatch(block);
        sepIndex = buffer.indexOf("\n\n");
      }
    }
    buffer += decoder.decode();
    buffer = buffer.replace(/\r\n/g, "\n");
    if (buffer.trim()) dispatch(buffer);
  } catch (err: any) {
    if (err?.name === "AbortError") {
      callbacks.onAbort?.();
      return;
    }
    throw err;
  }
}
