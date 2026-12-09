import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, errorMessage, formatMetric, formatTime, post, shortId, TestRun, TestSuite, testStatusLabels } from "./api";
import { EmptyState, ErrorNotice, JsonPanel, RunLink, StatusBadge } from "./components";

const summaryLabels: Record<string, string> = {
  passed: "检查通过", failed: "检查未通过", execution_failed: "执行出错", grader_error: "评分出错",
  not_run: "未运行", not_evaluated: "未评测", completed: "已完成", running: "执行中",
  planned: "计划用例", planned_count: "计划用例", evaluated: "已评测", cancelled: "已取消",
  checked_unscored: "已检查 · 未评分", graded_count: "有效评分数", executed_count: "已执行",
  graded_case_pass_rate: "已评分用例通过率", grading_coverage: "评分覆盖率",
};
export default function Tests() {
  const { testRunId } = useParams();
  const navigate = useNavigate();
  const [suites, setSuites] = useState<TestSuite[]>([]);
  const [suiteId, setSuiteId] = useState("");
  const [history, setHistory] = useState<TestRun[]>([]);
  const [batch, setBatch] = useState<TestRun | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [revision, setRevision] = useState(0);
  const createKey = useRef<string | null>(null);
  const suite = suites.find((item) => item.suite_id === suiteId);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([api<{ items: TestSuite[] }>("/api/test-suites", { signal: controller.signal }), api<{ items: TestRun[] }>("/api/test-runs", { signal: controller.signal })])
      .then(([available, previous]) => {
        if (controller.signal.aborted) return;
        setSuites(available.items); setHistory(previous.items);
        setSuiteId((value) => value || available.items.find((item) => item.available)?.suite_id || available.items[0]?.suite_id || "");
      }).catch((cause) => { if (!controller.signal.aborted) setError(errorMessage(cause)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [revision]);

  useEffect(() => {
    setBatch(null);
    if (!testRunId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const value = await api<TestRun>(`/api/test-runs/${encodeURIComponent(testRunId)}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setBatch(value); setError("");
        setHistory((current) => [value, ...current.filter((item) => item.test_run_id !== value.test_run_id)]);
        if (["queued", "running", "pending"].includes(value.status)) timer = setTimeout(() => void load(), 1800);
      } catch (cause) { if (!controller.signal.aborted) setError(errorMessage(cause)); }
    };
    void load();
    return () => { controller.abort(); if (timer) clearTimeout(timer); };
  }, [testRunId, revision]);

  async function start() {
    if (!suite?.available || starting) return;
    setStarting(true); setError("");
    createKey.current ??= crypto.randomUUID();
    try {
      const next = await post<TestRun>("/api/test-runs", { suite_id: suite.suite_id, idempotency_key: createKey.current });
      createKey.current = null; setBatch(next);
      setHistory((current) => [next, ...current.filter((item) => item.test_run_id !== next.test_run_id)]);
      navigate(`/harness/tests/${encodeURIComponent(next.test_run_id)}`);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setStarting(false); }
  }

  return <>
    <div className="ws-page-heading"><div><p className="ws-eyebrow">EVALUATION</p><h1>固定测试</h1><p>运行固定问题，检查执行记录，并保留所有已开始和未开始的用例。</p></div><button className="ws-button" onClick={() => setRevision((value) => value + 1)}>刷新</button></div>
    <ErrorNotice error={error} />
    <div className="ws-two-column">
      <aside className="ws-stack">
        <section className="ws-card ws-panel"><h2>启动新的测试批次</h2>
          <label className="ws-field">固定测试集<select value={suiteId} onChange={(event) => { setSuiteId(event.target.value); createKey.current = null; }} disabled={starting || !suites.length}>{!suites.length && <option value="">{loading ? "正在读取…" : "暂无测试集"}</option>}{suites.map((item) => <option key={item.suite_id} value={item.suite_id}>{item.name}{!item.available ? " · 不可用" : ""}</option>)}</select></label>
          {suite && <div className="ws-suite-description"><p>{suite.description ?? suite.name}</p><p className="ws-muted">数据集版本：{suite.dataset_version}</p><p className="ws-muted">计划用例：{suite.cases?.length ?? "未记录"}</p>{!suite.available && <p className="ws-notice">{suite.unavailable_reason ?? "此测试集尚未具备运行条件。"}</p>}</div>}
          <p className="ws-muted">使用服务器当前可用的配置和代码创建新运行。模型调用会消耗实际额度。</p>
          <button className="ws-button ws-button-primary ws-full" onClick={() => void start()} disabled={!suite?.available || starting}>{starting ? "正在创建批次…" : createKey.current ? "重试创建同一批次" : "运行测试 · 新建任务"}</button>
          <p className="ws-small-note">若只想检查已有答案，请打开对应运行，点击“检查这次结果”。该操作不重新生成回答。</p>
          {suite?.cases?.length ? <details className="ws-section-details"><summary>查看固定用例清单</summary><ol className="ws-case-preview">{suite.cases.map((item) => <li key={item.case_id}><code>{item.case_id}</code><p>{item.input ?? "任务文本未提供"}</p></li>)}</ol></details> : null}
        </section>
        <section className="ws-card ws-panel"><h2>已保存的批次</h2>{history.length ? <ul className="ws-batch-list">{history.map((item) => <li key={item.test_run_id}><Link to={`/harness/tests/${encodeURIComponent(item.test_run_id)}`} aria-current={testRunId === item.test_run_id ? "page" : undefined}><div><strong>{item.suite_id ?? item.dataset_version}</strong><small>{formatTime(item.created_at)} · {shortId(item.test_run_id)}</small></div><StatusBadge status={item.status} /></Link></li>)}</ul> : <p className="ws-muted">还没有测试批次。</p>}</section>
      </aside>
      <section className="ws-card ws-panel ws-test-report">
        {!batch ? <EmptyState title={testRunId ? "正在读取测试报告…" : "选择一个批次查看报告"}><p>结果来自实际运行；尚未执行和评分的项会保留在清单中。</p></EmptyState> : <>
          <div className="ws-section-heading"><div><h2>批次报告</h2><p className="ws-id ws-muted">{batch.test_run_id}</p></div><StatusBadge status={batch.status} /></div>
          <div className="ws-inline ws-muted"><span>计划 {batch.planned_count} 条</span><span>数据集 {batch.dataset_version}</span><span>模式 {batch.execution_mode ?? "见运行详情"}</span></div>
          {["queued", "running", "pending"].includes(batch.status) && <p className="ws-notice" role="status">批次尚未完成。以下为当前已保存的进度，未完成项继续保留。</p>}
          <div className="ws-stat-grid">{Object.entries(batch.summary ?? {}).map(([key, value]) => <div className="ws-stat" key={key}><span>{summaryLabels[key] ?? key}</span><strong>{formatMetric(key, value)}</strong></div>)}</div>
          <p className="ws-muted">通过率只计算已有有效评分的用例，分母为通过数 + 未通过数；计划总数为 {batch.planned_count} 条。执行出错、未运行、无评分和评分错误单列。没有事实标注时不提供答案正确率。</p>
          <div className="ws-table-scroll"><table className="ws-table"><thead><tr><th>用例 / 问题</th><th>执行状态</th><th>检查结果</th><th>运行 / 评测记录</th></tr></thead><tbody>{(batch.results ?? []).map((item) => <tr key={item.case_id}>
            <td><code>{item.case_id}</code><p className="ws-case-input">{item.input}</p>{item.error && <p className="ws-inline-error">{errorMessage(item.error)}</p>}</td>
            <td><StatusBadge status={item.status} label={testStatusLabels[item.status] ?? item.status} /></td>
            <td>{item.passed == null ? <span className="ws-muted">{item.status === "grader_error" ? "评分出错" : "未判定"}</span> : <StatusBadge status={item.passed ? "passed" : "failed"} label={item.passed ? "通过" : "未通过"} />}{item.score != null && <small>评分 {item.score}</small>}</td>
            <td><RunLink id={item.run_id} />{item.evaluation_id ? <Link className="ws-link ws-block-link" to={`/harness/evaluations/${encodeURIComponent(item.evaluation_id)}`}>查看评测</Link> : <small>尚无评测记录</small>}</td>
          </tr>)}</tbody></table></div>
          {!(batch.results ?? []).length && <p className="ws-notice">服务端尚未返回计划用例明细；不会将缺失项算为失败。</p>}
          <div className="ws-actions"><Link className="ws-button" to={`/harness/compare?baseline_id=${encodeURIComponent(batch.test_run_id)}`}>以此批次作为对比基线</Link></div>
          <JsonPanel title="本批次配置和版本" value={{ dataset_version: batch.dataset_version, dataset_hash: batch.dataset_hash, config_snapshot: batch.config_snapshot }} />
        </>}
      </section>
    </div>
  </>;
}
