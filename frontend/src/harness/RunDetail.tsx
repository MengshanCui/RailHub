import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, duration, errorMessage, Evaluation, formatDuration, formatTime, post, Run, terminalStatuses } from "./api";
import { AnswerText, ConnectionNotice, EmptyState, ErrorNotice, EvaluationView, EventTimeline, EvidenceList, ExecutedSteps, JsonPanel, RunLink, RunOutcome } from "./components";
import { useRun } from "./useRun";

type View = "task" | "timeline" | "evidence" | "checks";
export default function RunDetail() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const { run, events, connection, error, refresh, reconnect, draft } = useRun(runId);
  const [view, setView] = useState<View>("timeline");
  const [busy, setBusy] = useState("");
  const [actionError, setActionError] = useState("");
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  useEffect(() => { setEvaluation(run?.latest_evaluation ?? null); }, [run?.run_id, run?.latest_evaluation?.evaluation_id]);
  useEffect(() => { setView("timeline"); setActionError(""); setBusy(""); }, [runId]);
  useEffect(() => {
    if (!evaluation || !["queued", "running"].includes(evaluation.status)) return;
    const controller = new AbortController();
    const timer = setInterval(() => {
      api<Evaluation>(`/api/evaluations/${encodeURIComponent(evaluation.evaluation_id)}`, { signal: controller.signal })
        .then((value) => { if (!controller.signal.aborted) setEvaluation(value); })
        .catch((cause) => { if (!controller.signal.aborted) setActionError(errorMessage(cause)); });
    }, 1500);
    return () => { controller.abort(); clearInterval(timer); };
  }, [evaluation?.evaluation_id, evaluation?.status]);

  async function action(kind: "cancel" | "resume" | "rerun" | "evaluations") {
    if (!run || busy) return;
    setBusy(kind); setActionError("");
    try {
      if (kind === "evaluations") {
        const value = await post<Evaluation>(`/api/runs/${encodeURIComponent(run.run_id)}/evaluations`);
        setEvaluation(value); setView("checks");
      } else {
        const value = await post<Run>(`/api/runs/${encodeURIComponent(run.run_id)}/${kind}`,
          kind === "rerun" ? { idempotency_key: crypto.randomUUID() } : {});
        if (kind === "rerun") navigate(`/harness/runs/${encodeURIComponent(value.run_id)}`);
        else { await refresh(); if (kind === "resume") reconnect(); }
      }
    } catch (cause) { setActionError(errorMessage(cause)); }
    finally { setBusy(""); }
  }

  const answer = run?.answer ?? draft.text;
  const evidence = run?.evidence ?? [];
  return <>
    <Link className="ws-back" to="/harness">← 全部运行</Link>
    <div className="ws-page-heading"><div><p className="ws-eyebrow">RUN DETAIL</p><h1>执行记录</h1><p className="ws-id">{runId}</p></div>{run && <RunOutcome run={run} />}</div>
    <ConnectionNotice connection={connection} error={error} retry={reconnect} />
    <ErrorNotice error={actionError} />
    {!run ? <EmptyState title={connection === "error" ? "未能读取运行" : "正在读取任务…"}><p>查看记录只读取已保存的数据，不会重新调用模型。</p></EmptyState> : <>
      <section className="ws-card ws-run-overview">
        <p className="ws-task-input">{run.input}</p>
        <dl className="ws-metadata">
          <div><dt>会话</dt><dd><Link className="ws-link ws-id" to={`/harness?session_id=${encodeURIComponent(run.session_id)}`}>{run.session_id}</Link></dd></div>
          <div><dt>创建时间</dt><dd>{formatTime(run.created_at)}</dd></div>
          <div><dt>排队耗时</dt><dd>{formatDuration(duration(run.created_at, run.started_at))}</dd></div>
          <div><dt>执行耗时</dt><dd>{run.finished_at ? formatDuration(duration(run.started_at, run.finished_at)) : ["running", "cancelling"].includes(run.status) ? "执行中" : "未记录"}</dd></div>
          <div><dt>执行模式</dt><dd>{run.execution_mode ?? run.mode ?? "未记录"}</dd></div>
          <div><dt>配置快照</dt><dd className="ws-id">{run.config_snapshot_id ?? "未记录"}</dd></div>
        </dl>
        {run.parent_run_id && <p className="ws-muted">本次是新运行，派生自 <RunLink id={run.parent_run_id} />。原记录保持不变。</p>}
        <div className="ws-actions">
          {["queued", "running"].includes(run.status) && <button className="ws-button ws-button-danger" disabled={!!busy} onClick={() => void action("cancel")}>{busy === "cancel" ? "正在请求…" : "停止任务"}</button>}
          {run.status === "cancelling" && <span className="ws-muted" role="status">取消已请求，等待执行器在安全边界停止。</span>}
          {run.status === "interrupted" && run.can_resume && <button className="ws-button ws-button-primary" disabled={!!busy} onClick={() => void action("resume")}>{busy === "resume" ? "正在恢复…" : "继续中断任务"}</button>}
          {terminalStatuses.has(run.status) && <button className="ws-button" title="使用相同问题和当前配置创建新运行、新会话，避免旧回答进入上下文。" disabled={!!busy} onClick={() => void action("rerun")}>{busy === "rerun" ? "正在创建…" : "重新运行（新会话）"}</button>}
          <button className="ws-button" disabled={!!busy || !terminalStatuses.has(run.status) || ["queued", "running"].includes(evaluation?.status ?? "")} onClick={() => void action("evaluations")}>{busy === "evaluations" ? "正在创建检查…" : "检查这次结果"}</button>
          <button className="ws-button ws-button-quiet" onClick={() => { setActionError(""); refresh().catch((cause) => setActionError(errorMessage(cause))); }}>刷新详情</button>
        </div>
        {run.status === "interrupted" && !run.can_resume && <p className="ws-notice">暂不能继续：{run.resume_reason ?? "后端未确认恢复条件。可创建新任务重新运行。"}</p>}
        <ErrorNotice error={run.error}>{run.error?.code && <code>{run.error.code}</code>}{run.error?.code && /KNOWLEDGE|COLLECTION|EMBEDDING/.test(run.error.code) && <Link className="ws-link" to="/harness/knowledge">打开知识库诊断 →</Link>}</ErrorNotice>
      </section>
      <section className="ws-card ws-detail-card">
        <div className="ws-tabs" role="tablist" aria-label="运行详情">
          {([{ id: "task", label: "任务与回答" }, { id: "timeline", label: `执行过程 · ${events.length}` }, { id: "evidence", label: `证据 · ${evidence.length}` }, { id: "checks", label: "配置与检查" }] as { id: View; label: string }[]).map((item) => <button key={item.id} role="tab" aria-selected={view === item.id} aria-controls={`panel-${item.id}`} id={`tab-${item.id}`} onClick={() => setView(item.id)}>{item.label}</button>)}
        </div>
        <div className="ws-tab-content" role="tabpanel" id={`panel-${view}`} aria-labelledby={`tab-${view}`}>
          {view === "task" && <><h2>最终输出</h2>{answer ? <AnswerText text={answer} evidence={evidence} prefix={run.run_id} /> : <p className="ws-muted">{["running", "queued"].includes(run.status) ? "任务尚未生成回答。" : "这次运行未保存最终回答。"}</p>}{draft.text && !run.answer && <p className="ws-muted">当前显示的是已记录的生成草稿；任务尚未保存最终结果。</p>}<h3 className="ws-section-title">来源片段</h3><EvidenceList evidence={evidence} prefix={run.run_id} compact /></>}
          {view === "timeline" && <><p className="ws-muted ws-panel-intro">事件来自后端持久记录。展开步骤查看输入、输出与错误；刷新或重连不会再次执行任务。</p><ExecutedSteps events={events} /><EventTimeline events={events} /></>}
          {view === "evidence" && <><p className="ws-muted ws-panel-intro">分别保留检索结果、重排信息和实际进入上下文的片段。引用存在仅说明来源可追溯。</p><EvidenceList evidence={evidence} prefix={run.run_id} /></>}
          {view === "checks" && <><h2>这次运行的检查</h2><EvaluationView evaluation={evaluation} /><h3 className="ws-section-title">执行时的配置快照</h3><p className="ws-muted">记录本次实际使用的配置、预算和版本；历史查看不会替换为当前配置。</p><JsonPanel title="展开配置与版本" value={run.config_snapshot} open /><JsonPanel title="已记录的使用量" value={run.usage ?? null} /></>}
        </div>
      </section>
    </>}
  </>;
}
