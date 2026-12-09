export type RunStatus = "queued" | "running" | "cancelling" | "completed" | "failed" | "cancelled" | "interrupted" | string;
export type StructuredError = { code?: string; message?: string; [key: string]: unknown };
export type Evidence = {
  evidence_id?: string; ref?: string; text?: string; source_id?: string; chunk_id?: string;
  title?: string; page?: string | number | null; url?: string | null; corpus_snapshot_id?: string;
  raw_score?: number | null; score_kind?: string; score_direction?: string;
  rerank_score?: number | null; retrieval_rank?: number | null; rerank_rank?: number | null;
  used_in_context?: boolean; cited?: boolean; content_hash?: string;
  [key: string]: unknown;
};
export type Evaluation = {
  evaluation_id: string; run_id: string; status: string; checks?: unknown;
  score?: number | null; passed?: boolean | null; grader_version?: string;
  error?: StructuredError | string | null; [key: string]: unknown;
};
export type Run = {
  run_id: string; input: string; session_id: string; status: RunStatus;
  outcome?: string | null; answer?: string | null; error?: StructuredError | null;
  created_at: string; started_at?: string | null; finished_at?: string | null;
  execution_mode?: string; mode?: string; config_snapshot?: Record<string, unknown>;
  config_snapshot_id?: string; parent_run_id?: string | null; terminal_seq?: number | null;
  evidence?: Evidence[]; evaluation_status?: string; latest_evaluation?: Evaluation | null;
  can_resume?: boolean; resume_reason?: string | null; usage?: Record<string, unknown>;
  [key: string]: unknown;
};
export type RunEvent = {
  schema_version?: number; event_id: string; run_id: string; seq: number; type: string;
  timestamp: string; step_id?: string | null; parent_step_id?: string | null;
  tool_call_id?: string | null; attempt?: number; payload: Record<string, unknown>;
};
export type RunPage = { items: Run[]; total: number; limit: number; offset: number };
export type TracePage = { items: RunEvent[]; next_seq: number; has_more: boolean };
export type TestCase = { case_id: string; input?: string; [key: string]: unknown };
export type TestSuite = {
  suite_id: string; name: string; dataset_version: string; content_hash?: string;
  cases?: TestCase[]; available: boolean; unavailable_reason?: string | null;
  description?: string; [key: string]: unknown;
};
export type TestResult = {
  case_id: string; input: string; status: string; run_id?: string | null;
  evaluation_id?: string | null; passed?: boolean | null; score?: number | null;
  error?: StructuredError | string | null; [key: string]: unknown;
};
export type TestRun = {
  test_run_id: string; status: string; suite_id?: string; dataset_version: string;
  dataset_hash?: string; config_snapshot?: Record<string, unknown>; planned_count: number;
  summary?: Record<string, number | string | null>; results: TestResult[];
  created_at?: string; finished_at?: string | null; execution_mode?: string;
  [key: string]: unknown;
};
export type ComparisonSide = {
  run_id?: string | null; answer?: string | null; score?: number | null;
  passed?: boolean | null; status?: string; evidence?: Evidence[];
  [key: string]: unknown;
};
export type Comparison = {
  baseline_id: string; candidate_id: string; comparable: boolean;
  condition_differences: { field: string; baseline: unknown; candidate: unknown }[];
  summary?: Record<string, unknown>; notes?: string[] | string;
  items: { case_id: string; transition: string; baseline?: ComparisonSide | null; candidate?: ComparisonSide | null; [key: string]: unknown }[];
};
export type KnowledgeStatus = {
  ready: boolean; status: string; error?: StructuredError | string | null;
  collection_count?: number | null; collection_name?: string; corpus_snapshot_id?: string;
  embedding_verified?: boolean | null; settings?: Record<string, unknown>;
  [key: string]: unknown;
};
export type ProbeResult = {
  status: string; data?: Evidence[] | Record<string, unknown>; evidence_refs?: string[];
  provenance?: Record<string, unknown>; truncated?: boolean;
  error?: StructuredError | string | null; [key: string]: unknown;
};

export class ApiError extends Error {
  constructor(message: string, public status: number, public body: unknown) {
    super(message); this.name = "ApiError";
  }
}
export function errorMessage(error: unknown, fallback = "请求未完成，请重试。") {
  if (error instanceof Error) return error.message;
  if (typeof error === "string") return error;
  if (error && typeof error === "object") {
    const value = error as Record<string, unknown>;
    if (typeof value.message === "string") return value.message;
    if (typeof value.detail === "string") return value.detail;
    if (value.error) return errorMessage(value.error, fallback);
    if (value.detail && typeof value.detail === "object") return errorMessage(value.detail, fallback);
    if (typeof value.code === "string") return value.code;
  }
  return fallback;
}
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...options, credentials: "same-origin",
    headers: { ...(typeof options.body === "string" ? { "Content-Type": "application/json" } : {}), ...options.headers },
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(errorMessage(body, `请求失败（HTTP ${response.status}）。`), response.status, body);
  return body as T;
}
export function post<T>(path: string, body: unknown = {}, signal?: AbortSignal) {
  return api<T>(path, { method: "POST", body: JSON.stringify(body), signal });
}
export function queryString(values: Record<string, string | number | undefined>) {
  const search = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== "") search.set(key, String(value)); });
  return search.toString();
}
export const terminalStatuses = new Set(["completed", "failed", "cancelled", "interrupted"]);
export const terminalEventTypes = new Set(["run.completed", "run.failed", "run.cancelled", "run.interrupted"]);
export const statusLabels: Record<string, string> = {
  queued: "排队中", running: "运行中", cancelling: "正在停止", completed: "已完成",
  failed: "运行失败", cancelled: "已取消", interrupted: "已中断", not_evaluated: "未评测",
  pending: "待运行", not_run: "未运行", error: "评分出错", passed: "通过", unavailable: "不可用",
  execution_failed: "执行出错", grader_error: "评分出错", checked_unscored: "已检查 · 未评分",
};
export const outcomeLabels: Record<string, string> = {
  answered: "已回答", insufficient_evidence: "资料不足", needs_clarification: "需要补充信息", partial: "部分完成",
};
export const testStatusLabels: Record<string, string> = { ...statusLabels, failed: "用例未通过", passed: "用例通过", checked_unscored: "已检查 · 未评分" };
export function formatMetric(key: string, value: unknown) {
  if (value === undefined || value === null) return "未计算";
  if (typeof value === "number" && /(?:_rate|_coverage)$/.test(key)) return `${(value * 100).toFixed(1)}%`;
  return displayValue(value);
}
export function isoDate(value?: string | null) {
  if (!value) return undefined;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
}
export function formatTime(value?: string | null) {
  if (!value) return "未记录";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(date);
}
export function duration(start?: string | null, end?: string | null) {
  if (!start || !end) return null;
  const value = new Date(end).getTime() - new Date(start).getTime();
  return Number.isFinite(value) && value >= 0 ? value : null;
}
export function formatDuration(ms?: number | null) {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return "未记录";
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;
}
export function shortId(id?: string | null) { return id ? (id.length > 16 ? `${id.slice(0, 12)}…` : id) : "未记录"; }
export function displayValue(value: unknown) {
  if (value === undefined || value === null) return "未记录";
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}
export function safeUrl(value: unknown) {
  if (typeof value !== "string") return null;
  try { const url = new URL(value); return ["http:", "https:"].includes(url.protocol) ? url.href : null; } catch { return null; }
}
