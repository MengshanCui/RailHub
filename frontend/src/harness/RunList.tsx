import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, duration, errorMessage, formatDuration, formatTime, isoDate, queryString, RunPage, shortId } from "./api";
import { EmptyState, ErrorNotice, RunLink, RunOutcome, StatusBadge } from "./components";

export default function RunList() {
  const [search, setSearch] = useSearchParams();
  const [status, setStatus] = useState(search.get("status") ?? "");
  const [session, setSession] = useState(search.get("session_id") ?? "");
  const [from, setFrom] = useState(search.get("from") ?? "");
  const [to, setTo] = useState(search.get("to") ?? "");
  const [page, setPage] = useState<RunPage | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [updated, setUpdated] = useState<string | null>(null);
  const offset = Math.max(0, Number(search.get("offset")) || 0);
  const query = queryString({
    status: search.get("status") ?? "", session_id: search.get("session_id") ?? "", limit: 20, offset,
    created_after: isoDate(search.get("from")),
    created_before: isoDate(search.get("to")),
  });

  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    setLoading(true);
    const load = async () => {
      if (busy) return;
      busy = true;
      try {
        const value = await api<RunPage>(`/api/runs?${query}`, { signal: controller.signal });
        if (!controller.signal.aborted) { setPage(value); setError(""); setUpdated(new Date().toISOString()); }
      } catch (cause) { if (!controller.signal.aborted) setError(errorMessage(cause)); }
      finally { busy = false; if (!controller.signal.aborted) setLoading(false); }
    };
    void load();
    const interval = setInterval(() => void load(), 6000);
    return () => { controller.abort(); clearInterval(interval); };
  }, [query, refresh]);

  function filter(event: FormEvent) {
    event.preventDefault();
    setSearch(queryString({ status, session_id: session.trim(), from, to }));
  }
  function paginate(next: number) { const value = new URLSearchParams(search); value.set("offset", String(next)); setSearch(value); }

  return <>
    <div className="ws-page-heading"><div><p className="ws-eyebrow">RUNS</p><h1>任务运行</h1><p>查看聊天与测试任务的真实执行记录。新需求从聊天页提交。</p></div><Link className="ws-button ws-button-primary" to="/chat">打开聊天 ↗</Link></div>
    <section className="ws-card">
      <form className="ws-filters" onSubmit={filter}>
        <label>任务状态<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">全部状态</option><option value="queued">排队中</option><option value="running">运行中</option><option value="cancelling">正在停止</option><option value="completed">已完成</option><option value="failed">运行失败</option><option value="cancelled">已取消</option><option value="interrupted">已中断</option></select></label>
        <label className="ws-filter-session">会话 ID<input value={session} onChange={(event) => setSession(event.target.value)} placeholder="筛选某次会话" /></label>
        <label>开始时间<input type="datetime-local" value={from} onChange={(event) => setFrom(event.target.value)} /></label>
        <label>结束时间<input type="datetime-local" value={to} min={from || undefined} onChange={(event) => setTo(event.target.value)} /></label>
        <button className="ws-button" type="submit">筛选</button>
      </form>
      <ErrorNotice error={error}><button className="ws-button ws-button-small" onClick={() => setRefresh((value) => value + 1)}>重试</button></ErrorNotice>
      <div className="ws-section-heading"><p className="ws-muted">{page ? `共 ${page.total} 条运行记录` : "正在读取记录…"}{updated && ` · 更新于 ${formatTime(updated)}`}</p><button className="ws-button ws-button-small" onClick={() => setRefresh((value) => value + 1)} disabled={loading}>刷新</button></div>
      {page?.items.length ? <div className="ws-table-scroll"><table className="ws-table"><thead><tr><th>任务 / 会话</th><th>状态</th><th>开始时间</th><th>执行耗时</th><th>执行模式 / 版本</th><th>评测</th></tr></thead><tbody>
        {page.items.map((run) => <tr key={run.run_id}>
          <td className="ws-task-cell"><RunLink id={run.run_id}>{run.input || run.run_id}</RunLink><small title={run.session_id}>会话 {shortId(run.session_id)}</small></td>
          <td><RunOutcome run={run} /></td>
          <td className="ws-nowrap">{formatTime(run.started_at ?? run.created_at)}</td>
          <td className="ws-nowrap">{run.finished_at ? formatDuration(duration(run.started_at, run.finished_at)) : run.status === "queued" ? "等待执行" : ["running", "cancelling"].includes(run.status) ? "执行中" : "未记录"}</td>
          <td><span>{run.execution_mode ?? run.mode ?? "未记录"}</span><small title={run.config_snapshot_id}>{shortId(run.config_snapshot_id)}</small></td>
          <td><StatusBadge status={run.evaluation_status ?? "not_evaluated"} /></td>
        </tr>)}
      </tbody></table></div> : !loading && <EmptyState title={search.size ? "没有符合筛选条件的运行" : "还没有运行记录"}><p>在聊天页提交需求后，任务会自动出现在这里；无需再次运行。</p></EmptyState>}
      {page && page.total > page.limit && <div className="ws-pagination"><button className="ws-button ws-button-small" onClick={() => paginate(Math.max(0, offset - page.limit))} disabled={offset === 0 || loading}>上一页</button><span>{offset + 1}–{Math.min(offset + page.items.length, page.total)} / {page.total}</span><button className="ws-button ws-button-small" onClick={() => paginate(offset + page.limit)} disabled={offset + page.limit >= page.total || loading}>下一页</button></div>}
    </section>
  </>;
}
