import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, Comparison, ComparisonSide, displayValue, errorMessage, formatMetric, formatTime, queryString, Run, RunEvent, shortId, TestRun, testStatusLabels, TracePage } from "./api";
import { EmptyState, ErrorNotice, EvidenceList, JsonPanel, RunLink, StatusBadge } from "./components";

const transitions: Record<string, string> = {
  fail_to_pass: "失败变通过", pass_to_fail: "通过变失败", both_pass: "均通过", both_fail: "均失败",
  grading_unavailable: "评分不可用", execution_failed: "执行出错",
  improved: "失败变通过", regressed: "通过变失败", failed_to_passed: "失败变通过", passed_to_failed: "通过变失败",
  both_passed: "均通过", both_failed: "均失败", stable_pass: "均通过", stable_fail: "均失败",
  incomplete: "单侧未完成", single_side_incomplete: "单侧未完成", one_sided: "单侧未完成",
  unscored: "评分不可用", not_evaluated: "评分不可用", evaluation_unavailable: "评分不可用",
  case_mismatch: "用例不匹配", unmatched: "用例不匹配", not_comparable: "不可直接比较",
};
const summaryLabels: Record<string, string> = {
  paired_count: "有效配对", valid_pairs: "有效配对", planned_count: "计划用例", improved: "失败变通过",
  regressed: "通过变失败", both_passed: "均通过", both_failed: "均失败", incomplete: "单侧未完成",
  unscored: "评分不可用", case_mismatch: "用例不匹配", total: "总用例", total_planned_cases: "计划用例并集", pairing_coverage: "有效配对覆盖率",
};
function Side({ value, title }: { value?: ComparisonSide | null; title: string }) {
  const [detail, setDetail] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  async function loadDetails() {
    if (!value?.run_id || loading) return;
    setLoading(true); setError("");
    try {
      const runId = value.run_id;
      const [run, first] = await Promise.all([
        api<Run>(`/api/runs/${encodeURIComponent(runId)}`),
        api<TracePage>(`/api/runs/${encodeURIComponent(runId)}/trace?after_seq=0&limit=500`),
      ]);
      const trace = [...first.items];
      let page = first;
      while (page.has_more) {
        const next = await api<TracePage>(`/api/runs/${encodeURIComponent(runId)}/trace?after_seq=${page.next_seq}&limit=500`);
        if (next.next_seq <= page.next_seq) throw new Error("执行记录游标没有前进。");
        trace.push(...next.items); page = next;
      }
      setDetail(run); setEvents(trace);
    } catch (cause) { setError(errorMessage(cause)); }
    finally { setLoading(false); }
  }
  return <div className="ws-comparison-side"><h3>{title}</h3>{!value ? <p className="ws-muted">这一侧没有对应结果。</p> : <>
    <div className="ws-inline"><StatusBadge status={value.status ?? "not_evaluated"} label={testStatusLabels[value.status ?? "not_evaluated"] ?? value.status} />{value.passed != null && <StatusBadge status={value.passed ? "passed" : "failed"} label={value.passed ? "检查通过" : "检查未通过"} />}{value.score != null && <span>评分 {value.score}</span>}</div>
    <div className="ws-answer">{value.answer ?? "尚无保存的答案。"}</div><RunLink id={value.run_id}>查看答案、证据与工具路径 →</RunLink>
    {value.run_id && !detail && <div className="ws-actions"><button className="ws-button ws-button-small" onClick={() => void loadDetails()} disabled={loading}>{loading ? "正在读取历史记录…" : "展开本侧证据与工具路径"}</button></div>}
    <ErrorNotice error={error} />
    {detail && <><h3 className="ws-section-title">证据</h3><EvidenceList evidence={detail.evidence ?? []} prefix={`compare-${title}-${detail.run_id}`} /><h3 className="ws-section-title">工具路径</h3>{events.some((event) => event.type.startsWith("tool.")) ? events.filter((event) => event.type.startsWith("tool.")).map((event) => <JsonPanel key={event.seq} title={`#${event.seq} ${String(event.payload.tool_name ?? "工具")} · ${event.type} · 尝试 ${event.attempt ?? 1}`} value={event.payload} />) : <p className="ws-muted">没有已保存的工具调用事件。</p>}</>}
  </>}</div>;
}
export default function Compare() {
  const [search, setSearch] = useSearchParams();
  const [history, setHistory] = useState<TestRun[]>([]);
  const [baseline, setBaseline] = useState(search.get("baseline_id") ?? "");
  const [candidate, setCandidate] = useState(search.get("candidate_id") ?? "");
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<{ items: TestRun[] }>("/api/test-runs", { signal: controller.signal }).then((value) => { if (!controller.signal.aborted) { setHistory(value.items); setLoaded(true); } }).catch((cause) => { if (!controller.signal.aborted) { setError(errorMessage(cause)); setLoaded(true); } });
    return () => controller.abort();
  }, [revision]);
  const a = search.get("baseline_id"); const b = search.get("candidate_id");
  useEffect(() => {
    setComparison(null);
    if (!a || !b || a === b) return;
    const controller = new AbortController();
    setLoading(true); setError("");
    api<Comparison>(`/api/comparisons?${queryString({ baseline_id: a, candidate_id: b })}`, { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) setComparison(value); })
      .catch((cause) => { if (!controller.signal.aborted) setError(errorMessage(cause)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [a, b, revision]);
  function compare(event: FormEvent) { event.preventDefault(); setSearch(queryString({ baseline_id: baseline, candidate_id: candidate })); }
  return <>
    <div className="ws-page-heading"><div><p className="ws-eyebrow">COMPARE</p><h1>修改前后对比</h1><p>先检查运行条件，再逐题查看变化。读取已保存报告不会调用模型。</p></div><button className="ws-button" onClick={() => setRevision((value) => value + 1)}>刷新</button></div>
    <ErrorNotice error={error} />
    <section className="ws-card ws-panel">
      <form className="ws-compare-form" onSubmit={compare}>
        <label className="ws-field">基线批次<select value={baseline} onChange={(event) => setBaseline(event.target.value)}><option value="">选择修改前的批次</option>{history.map((item) => <option key={item.test_run_id} value={item.test_run_id}>{item.suite_id ?? item.dataset_version} · {formatTime(item.created_at)} · {shortId(item.test_run_id)} · {item.status}</option>)}</select></label>
        <span className="ws-compare-arrow" aria-hidden="true">→</span>
        <label className="ws-field">候选批次<select value={candidate} onChange={(event) => setCandidate(event.target.value)}><option value="">选择修改后的批次</option>{history.map((item) => <option key={item.test_run_id} value={item.test_run_id} disabled={item.test_run_id === baseline}>{item.suite_id ?? item.dataset_version} · {formatTime(item.created_at)} · {shortId(item.test_run_id)} · {item.status}</option>)}</select></label>
        <button type="submit" className="ws-button ws-button-primary" disabled={!baseline || !candidate || baseline === candidate || loading}>{loading ? "正在读取…" : "对比结果"}</button>
      </form>
    </section>
    {loaded && !history.length && <section className="ws-card"><EmptyState title="尚无基线"><p>先运行固定测试，保存第一份报告；修改后再运行同一测试集，得到候选报告。</p><Link className="ws-button" to="/harness/tests">打开固定测试</Link></EmptyState></section>}
    {loaded && history.length === 1 && !comparison && <section className="ws-card"><EmptyState title="还需要第二份测试报告"><p>已有一份批次记录。用修改后的配置运行同一测试集后即可对比。</p></EmptyState></section>}
    {comparison && <>
      <section className="ws-card ws-panel"><h2>1. 运行条件差异</h2>
        {!comparison.comparable && <p className="ws-notice">两份报告不满足全部直接对比条件。请结合下面的条件差异和未配对项解读结果。</p>}
        {(comparison.condition_differences ?? []).length ? <div className="ws-table-scroll"><table className="ws-table"><thead><tr><th>条件</th><th>基线</th><th>候选</th></tr></thead><tbody>{comparison.condition_differences.map((item) => <tr key={item.field}><td><code>{item.field}</code></td><td className="ws-break">{displayValue(item.baseline)}</td><td className="ws-break">{displayValue(item.candidate)}</td></tr>)}</tbody></table></div> : <p className="ws-muted">后端未发现已记录条件的差异。相同配置下的单次结果变化不能视为稳定提升。</p>}
        {comparison.notes && <div className="ws-notice">{(Array.isArray(comparison.notes) ? comparison.notes : [comparison.notes]).map((note, index) => <p key={index}>{note}</p>)}</div>}
      </section>
      <section className="ws-card ws-panel"><h2>2. 汇总与有效配对</h2><div className="ws-stat-grid">{Object.entries(comparison.summary ?? {}).map(([key, value]) => <div className="ws-stat" key={key}><span>{summaryLabels[key] ?? transitions[key] ?? key}</span><strong>{formatMetric(key, value)}</strong></div>)}</div><p className="ws-muted">缺失运行、未评分、评分错误及用例变化单列，不补为失败。多项条件同时变化时，无法将差异单独归因于某一个修改。</p></section>
      <section className="ws-card ws-panel"><h2>3. 逐题变化</h2>{comparison.items.length ? <div className="ws-comparison-cases">{comparison.items.map((item) => <details key={`${comparison.baseline_id}:${comparison.candidate_id}:${item.case_id}`} className="ws-comparison-case"><summary><code>{item.case_id}</code><span>{transitions[item.transition] ?? item.transition}</span></summary><div className="ws-comparison-grid"><Side title="基线" value={item.baseline} /><Side title="候选" value={item.candidate} /></div></details>)}</div> : <EmptyState title="暂无可配对结果"><p>检查批次是否已经执行、是否包含相同用例及可用评分。</p></EmptyState>}</section>
    </>}
  </>;
}
