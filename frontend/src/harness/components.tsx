import { Fragment, ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import {
  api, displayValue, errorMessage, Evaluation, Evidence, formatDuration, formatTime,
  outcomeLabels, Run, RunEvent, safeUrl, shortId, statusLabels,
} from "./api";
import type { ConnectionState } from "./useRun";

export function StatusBadge({ status, label }: { status?: string | null; label?: string }) {
  const value = status ?? "not_evaluated";
  return <span className={`ws-badge ws-status-${value.replace(/[^a-z_]/g, "")}`}>{label ?? statusLabels[value] ?? value}</span>;
}
export function ErrorNotice({ error, children }: { error: unknown; children?: ReactNode }) {
  if (!error) return null;
  return <div className="ws-notice ws-notice-error" role="alert"><p>{errorMessage(error)}</p>{children}</div>;
}
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="ws-empty"><h3>{title}</h3>{children && <div>{children}</div>}</div>;
}
export function JsonPanel({ title, value, open = false }: { title: string; value: unknown; open?: boolean }) {
  return <details className="ws-json" open={open || undefined}><summary>{title}</summary><pre>{displayValue(value)}</pre></details>;
}
export function ConnectionNotice({ connection, error, retry }: { connection: ConnectionState; error?: string; retry?: () => void }) {
  if (connection === "live") return <span className="ws-live" role="status"><span />正在接收执行事件</span>;
  if (connection === "loading") return <span className="ws-muted" role="status">正在读取执行记录…</span>;
  if (connection === "closed" && !error) return null;
  return <div className="ws-notice" role="status">
    <p>{connection === "reconnecting" ? "事件连接正在恢复，任务继续在后台运行。" : error || "暂时无法读取记录。"}</p>
    {connection === "reconnecting" && error && <p className="ws-muted">{error}</p>}
    {retry && <button className="ws-button ws-button-small" onClick={retry}>重新读取记录</button>}
  </div>;
}

export function RunLink({ id, children }: { id?: string | null; children?: ReactNode }) {
  return id ? <Link className="ws-link" to={`/harness/runs/${encodeURIComponent(id)}`}>{children ?? shortId(id)}</Link> : <span className="ws-muted">未运行</span>;
}
export function RunOutcome({ run }: { run: Run }) {
  return <div className="ws-inline"><StatusBadge status={run.status} />{run.outcome && <span className="ws-muted">{outcomeLabels[run.outcome] ?? run.outcome}</span>}</div>;
}

const eventLabels: Record<string, string> = {
  "run.created": "任务已保存", "run.started": "开始执行", "run.interrupted": "执行中断",
  "run.resumed": "继续执行", "run.resume_requested": "已请求恢复", "preflight.started": "检查运行条件", "preflight.completed": "运行条件检查完成",
  "preflight.failed": "运行条件检查失败", "model.started": "请求模型", "model.completed": "模型调用完成",
  "model.failed": "模型调用失败", "tool.requested": "模型提出工具调用", "tool.started": "执行工具",
  "tool.completed": "工具执行完成", "tool.failed": "工具执行失败", "tool.cancelled": "工具调用已取消", "retrieval.completed": "检索完成",
  "rerank.completed": "重排序完成", "context.prepared": "上下文已准备", "context.compacted": "上下文已压缩",
  "retry.scheduled": "准备重试", "budget.exceeded": "达到执行限制", "answer.delta": "收到回答片段",
  "answer.final": "保存最终回答", "run.cancel_requested": "已请求停止", "run.cancelled": "任务已停止",
  "run.completed": "任务执行结束", "run.failed": "任务执行失败", "checkpoint.saved": "已保存检查点",
};
function eventTone(event: RunEvent) {
  if (event.type.endsWith(".failed") || event.type === "budget.exceeded") return "error";
  if (event.type.endsWith(".completed") || event.type === "answer.final") return "done";
  if (event.type.includes("cancel") || event.type.includes("interrupt") || event.type === "retry.scheduled") return "paused";
  return "active";
}
function eventAnchor(runId: string, sequence: number) { return `event-${encodeURIComponent(runId)}-${sequence}`; }
function ArtifactView({ artifactId }: { artifactId: string }) {
  const [value, setValue] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  async function load() {
    if (loading) return;
    setLoading(true); setError("");
    try { setValue(await api(`/api/artifacts/${encodeURIComponent(artifactId)}`)); }
    catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(false); }
  }
  return <div className="ws-artifact">{value === null ? <button className="ws-button ws-button-small" onClick={() => void load()} disabled={loading}>{loading ? "正在读取已保存输出…" : "查看实际输出"}</button> : <JsonPanel title="已保存的实际输出" value={value} open />}<ErrorNotice error={error} /></div>;
}
export function EventTimeline({ events, compact = false }: { events: RunEvent[]; compact?: boolean }) {
  if (!events.length) return <p className="ws-muted">尚未读取到执行事件。</p>;
  const visible = compact ? events.slice(-12) : events;
  return <>
    {compact && events.length > 12 && <p className="ws-muted">显示最近 12 条；完整记录包含 {events.length} 条事件。</p>}
    <ol className={`ws-timeline ${compact ? "ws-timeline-compact" : ""}`}>
      {visible.map((event) => {
        const payload = event.payload ?? {};
        const tool = payload.tool_name ?? payload.name;
        const latency = payload.duration_ms ?? payload.latency_ms;
        const visiblePayload = compact ? Object.fromEntries(Object.entries(payload).filter(([key]) => ["tool_name", "status", "evidence_count", "latency_ms", "duration_ms", "model_turn", "outcome", "next_attempt", "error_code"].includes(key))) : payload;
        return <li key={`${event.run_id}:${event.seq}`} className={`ws-event ws-event-${eventTone(event)}`}>
          <span className="ws-event-seq" aria-label={`事件 ${event.seq}`}>{event.seq}</span>
          <details id={eventAnchor(event.run_id, event.seq)} className="ws-event-detail">
            <summary>
              <span className="ws-event-name">{eventLabels[event.type] ?? event.type}{typeof tool === "string" && <code>{tool}</code>}</span>
              <span className="ws-event-time">{formatTime(event.timestamp)}{typeof latency === "number" && <small>{formatDuration(latency)}</small>}</span>
            </summary>
            <div className="ws-event-body">
              <div className="ws-inline ws-muted"><code>{event.type}</code>{event.step_id && <span>步骤 {event.step_id}</span>}{event.attempt !== undefined && <span>第 {event.attempt} 次尝试</span>}</div>
              {!!payload.error && <ErrorNotice error={payload.error} />}
              <pre>{displayValue(visiblePayload)}</pre>
              {!compact && typeof payload.output_ref === "string" && <ArtifactView artifactId={payload.output_ref} />}
            </div>
          </details>
        </li>;
      })}
    </ol>
  </>;
}
export function ExecutedSteps({ events }: { events: RunEvent[] }) {
  const steps = new Map<string, RunEvent>();
  for (const event of events) if (event.step_id) steps.set(`${event.step_id}:${event.attempt ?? 1}`, event);
  if (!steps.size) return null;
  return <details className="ws-section-details"><summary>按实际步骤定位</summary><p className="ws-muted">每个按钮对应已经记录的步骤和尝试；点击展开时间线中的最新事件。</p><div className="ws-step-map">
    {[...steps.entries()].map(([key, event]) => <button key={key} className={`ws-step-chip ws-event-${eventTone(event)}`} onClick={() => {
      const target = document.getElementById(eventAnchor(event.run_id, event.seq));
      if (target instanceof HTMLDetailsElement) target.open = true;
      target?.scrollIntoView({ behavior: "smooth", block: "center" });
    }}><strong>{event.step_id}</strong><span>{eventLabels[event.type] ?? event.type}</span><small>尝试 {event.attempt ?? 1}</small></button>)}
  </div></details>;
}

function evidenceAnchor(prefix: string, ref: string) { return `evidence-${encodeURIComponent(prefix)}-${encodeURIComponent(ref)}`; }
export function AnswerText({ text, evidence = [], prefix }: { text: string; evidence?: Evidence[]; prefix: string }) {
  const refs = new Set(evidence.flatMap((item) => item.ref ? [item.ref.replace(/^\[|\]$/g, "")] : []));
  return <div className="ws-answer">{text.split(/(\[S\d+\])/g).map((part, index) => {
    const ref = part.slice(1, -1);
    return refs.has(ref) ? <a key={index} className="ws-citation" href={`#${evidenceAnchor(prefix, ref)}`} onClick={() => {
      const target = document.getElementById(evidenceAnchor(prefix, ref));
      if (target instanceof HTMLDetailsElement) target.open = true;
      let parent = target?.parentElement;
      while (parent) { if (parent instanceof HTMLDetailsElement) parent.open = true; parent = parent.parentElement; }
    }}>{part}</a> : <Fragment key={index}>{part}</Fragment>;
  })}</div>;
}
export function EvidenceList({ evidence, prefix, compact = false }: { evidence: Evidence[]; prefix: string; compact?: boolean }) {
  if (!evidence.length) return <p className="ws-muted">这次运行尚无已保存的证据片段。</p>;
  return <div className="ws-evidence-list">{evidence.map((item, index) => {
    const ref = item.ref?.replace(/^\[|\]$/g, "") ?? item.evidence_id ?? `item-${index + 1}`;
    const url = safeUrl(item.url);
    const source = item.title || item.source_id?.split(/[\\/]/).pop() || "来源未命名";
    return <details key={item.evidence_id ?? `${ref}:${index}`} id={evidenceAnchor(prefix, ref)} className="ws-evidence">
      <summary><span className="ws-evidence-ref">{item.ref ? `[${ref}]` : `片段 ${index + 1}`}</span><span>{source}</span>{item.page != null && <small>页 {String(item.page)}</small>}</summary>
      <div className="ws-evidence-body">
        <p className="ws-evidence-text">{item.text || "未保存片段正文。"}</p>
        {url && <a className="ws-link" href={url} target="_blank" rel="noopener noreferrer">打开原始来源 ↗</a>}
        {!compact && <>
          <dl className="ws-metadata ws-metadata-small">
            <div><dt>source_id</dt><dd>{item.source_id ?? "未记录"}</dd></div>
            <div><dt>chunk_id</dt><dd>{item.chunk_id ?? "未记录"}</dd></div>
            <div><dt>语料版本</dt><dd>{item.corpus_snapshot_id ?? "未记录"}</dd></div>
            <div><dt>检索排名</dt><dd>{item.retrieval_rank ?? "未记录"}</dd></div>
            <div><dt>原始检索分数</dt><dd>{item.raw_score ?? "未记录"}{item.score_kind && ` · ${item.score_kind}`}{item.score_direction && ` · ${item.score_direction}`}</dd></div>
            <div><dt>重排分数 / 排名</dt><dd>{item.rerank_score ?? "未记录"} / {item.rerank_rank ?? "未记录"}</dd></div>
          </dl>
          <div className="ws-inline ws-muted"><span>{item.used_in_context === true ? "已进入生成上下文" : item.used_in_context === false ? "未进入生成上下文" : "上下文使用情况未记录"}</span><span>{item.cited === true ? "最终回答已引用" : item.cited === false ? "最终回答未引用" : "引用状态未记录"}</span></div>
          <JsonPanel title="证据元数据与内容哈希" value={Object.fromEntries(Object.entries(item).filter(([key]) => key !== "text"))} />
        </>}
      </div>
    </details>;
  })}</div>;
}

export function EvaluationView({ evaluation }: { evaluation?: Evaluation | null }) {
  if (!evaluation) return <EmptyState title="尚未评测"><p>运行完成与答案正确是不同的状态。执行检查后，这里会展示实际结果。</p></EmptyState>;
  const checks = Array.isArray(evaluation.checks) ? evaluation.checks : evaluation.checks && typeof evaluation.checks === "object"
    ? Object.entries(evaluation.checks).map(([name, value]) => typeof value === "object" && value !== null ? { name, ...value as object } : { name, passed: value }) : [];
  const assertions = Array.isArray(evaluation.assertions) ? evaluation.assertions as Record<string, unknown>[] : [];
  return <div className="ws-evaluation">
    <div className="ws-inline"><StatusBadge status={evaluation.status} /><code>{evaluation.evaluation_id}</code><span className="ws-muted">评分器 {evaluation.grader_version ?? "未记录"}</span></div>
    <p className="ws-muted">机械检查验证执行记录和引用结构；通过机械检查不等于事实正确。</p>
    <ErrorNotice error={evaluation.error} />
    {evaluation.score != null && <p>评分：<strong>{evaluation.score}</strong></p>}
    {checks.length > 0 ? <ul className="ws-check-list">{checks.map((value, index) => {
      const check = value as Record<string, unknown>;
      const name = check.name ?? check.check_id ?? check.id ?? `检查 ${index + 1}`;
      const passed = typeof check.passed === "boolean" ? check.passed : null;
      return <li key={String(name)}><div><strong>{String(name)}</strong>{typeof check.message === "string" && <p className="ws-muted">{check.message}</p>}{typeof check.reason === "string" && <p className="ws-muted">{check.reason}</p>}</div><StatusBadge status={passed === true ? "passed" : passed === false ? "failed" : "not_evaluated"} label={passed === true ? "通过" : passed === false ? "未通过" : typeof check.status === "string" ? check.status : "未判定"} /></li>;
    })}</ul> : <p className="ws-muted">尚无可显示的逐项检查结果。</p>}
    {assertions.length > 0 && <><h3 className="ws-section-title">测试用例的评分规则</h3><ul className="ws-check-list">{assertions.map((item, index) => <li key={String(item.name ?? index)}><div><strong>{String(item.name ?? `规则 ${index + 1}`)}</strong>{typeof item.message === "string" && <p className="ws-muted">{item.message}</p>}<JsonPanel title="规则与依据" value={item} /></div><StatusBadge status={item.passed === true ? "passed" : item.passed === false ? "failed" : "not_evaluated"} label={item.passed === true ? "通过" : item.passed === false ? "未通过" : "未判定"} /></li>)}</ul></>}
    <JsonPanel title="完整评测记录" value={evaluation} />
  </div>;
}
