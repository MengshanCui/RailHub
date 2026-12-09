import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import "./harness.css";

type Task = { id: string; origin: string; max_steps: number };
type Feedback = "actionable" | "generic";
type Source = "mock" | "provider";
type Provider = { configured: boolean; model: string };
type Run = {
  run_id: string;
  task_id: string;
  timestamp: string;
  step_id: number;
  verifier_passed: boolean;
  latency_ms: number;
  termination_reason: string;
};
type Step = {
  sequence: number;
  step_id: number;
  tool_name: string;
  tool_arguments: unknown;
  tool_result: { ok: boolean };
  error_message: string | null;
};
type Detail = {
  run: Run;
  source: Source;
  model: string;
  feedback: Feedback;
  steps: Step[];
  diagnosis: { first_observed_issue: { step_id: number; tool_name: string | null } | null; recovered_and_verified: boolean };
  verification: { passed_count: number; total: number; checks: { case_id: string; passed: boolean; regression: boolean }[] };
  diff: string | null;
};
type View = "steps" | "checks" | "diff";

const descriptions: Record<string, { name: string; goal: string }> = {
  "chunk-budget": { name: "修复文档切块", goal: "把空格也计入长度限制，并保留符合预算的句子重叠。" },
  "embedding-batch": { name: "优化向量批处理", goal: "避免重复计算相同文本的向量，并保持原始输入顺序。" },
  "rerank-duplicate": { name: "修复重排去重", goal: "让重排保留两条内容不同的高分文档。" },
};
const toolNames: Record<string, string> = {
  list_files: "查看可用文件",
  read_file: "读取代码",
  edit_file: "修改代码",
  run_tests: "执行可见测试",
  finish_task: "提交独立验收",
};
const feedbackNames = { actionable: "具体报错", generic: "笼统报错" };
const views: { id: View; label: string }[] = [
  { id: "steps", label: "执行轨迹" }, { id: "checks", label: "验收明细" }, { id: "diff", label: "代码改动" },
];
const timeFormat = new Intl.DateTimeFormat("zh-CN", {
  month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false,
});

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/harness${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : "请求失败，请重试。");
  }
  return response.json();
}

export default function CodeTasks() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskId, setTaskId] = useState("");
  const [feedback, setFeedback] = useState<Feedback>("actionable");
  const [source, setSource] = useState<Source>("mock");
  const [provider, setProvider] = useState<Provider | null>(null);
  const [history, setHistory] = useState<Run[]>([]);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [view, setView] = useState<View>("steps");
  const [pending, setPending] = useState<"loading" | "running" | null>("loading");
  const [error, setError] = useState("");
  const task = tasks.find((item) => item.id === taskId);

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    Promise.all([request<Task[]>("/tasks", options), request<Run[]>("/runs", options), request<Provider>("/provider", options)])
      .then(([available, recent, connection]) => {
        setTasks(available);
        setTaskId(available[0]?.id ?? "");
        setHistory(recent);
        setProvider(connection);
      })
      .catch((cause) => { if (!controller.signal.aborted) setError(cause.message); })
      .finally(() => { if (!controller.signal.aborted) setPending(null); });
    return () => controller.abort();
  }, []);

  async function runTask() {
    setPending("running");
    setError("");
    try {
      const next = await request<Detail>("/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: taskId, feedback, source }),
      });
      setDetail(next);
      setView("steps");
      setHistory((recent) => [next.run, ...recent].slice(0, 12));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "运行失败，请重试。");
    } finally {
      setPending(null);
    }
  }

  async function openRun(runId: string) {
    setPending("loading");
    setError("");
    try {
      setDetail(await request<Detail>(`/runs/${runId}`));
      setView("steps");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "无法读取这次运行。");
    } finally {
      setPending(null);
    }
  }

  return (
    <div className="harness">
      <nav className="harness-nav" aria-label="RailHub">
        <div className="harness-nav-inner">
          <Link to="/" className="harness-logo">RailHub</Link>
          <div className="harness-nav-links">
            <Link to="/chat">RAG 问答</Link>
            <Link to="/harness">任务监控</Link>
            <Link to="/harness/code-tasks" aria-current="page">代码实验</Link>
          </div>
        </div>
      </nav>
      <main className="harness-main">
        <header className="harness-heading">
          <div>
            <h1>代码任务实验</h1>
            <p>原有的独立代码修复实验。Mock 轨迹仅用于实验，不计入真实问答与知识任务结果。</p>
          </div>
          <span className="harness-mode">{source === "provider" ? "OpenAI · 按用量计费" : "本地 Mock · 免费"}</span>
        </header>

        {error && <p className="harness-error" role="alert">{error}</p>}
        <div className="harness-grid">
          <aside className="harness-sidebar" aria-label="运行设置">
            <section className="harness-card harness-settings">
              <h2>运行设置</h2>
              <label htmlFor="harness-task">代码任务</label>
              <select id="harness-task" value={taskId} onChange={(event) => setTaskId(event.target.value)} disabled={!tasks.length || pending !== null}>
                {!tasks.length && <option value="">正在读取任务</option>}
                {tasks.map((item) => <option key={item.id} value={item.id}>{descriptions[item.id]?.name ?? item.id}</option>)}
              </select>
              {task && <div className="harness-task-note">
                <p>{descriptions[task.id]?.goal}</p>
                <code>{task.origin}</code>
              </div>}
              <label htmlFor="harness-source">模型来源</label>
              <select id="harness-source" value={source} onChange={(event) => setSource(event.target.value as Source)} disabled={pending !== null}>
                <option value="mock">本地 Mock（免费）</option>
                <option value="provider" disabled={!provider?.configured}>
                  {provider?.configured ? `OpenAI ${provider.model}（付费）` : "OpenAI（密钥未配置）"}
                </option>
              </select>
              {source === "provider" && <p className="harness-task-note">运行前检查 Docker。模型请求按实际用量计费。</p>}
              <label htmlFor="harness-feedback">错误反馈</label>
              <select id="harness-feedback" value={feedback} onChange={(event) => setFeedback(event.target.value as Feedback)} disabled={pending !== null}>
                <option value="actionable">具体报错</option>
                <option value="generic">笼统报错</option>
              </select>
              <button className="harness-run" onClick={runTask} disabled={!task || pending !== null}>
                {pending === "running" ? "正在运行…" : source === "provider" ? "运行付费任务" : "运行任务"}
              </button>
            </section>

            <section className="harness-card harness-history">
              <h2>最近运行</h2>
              {!history.length && <p className="harness-muted">完成的任务会出现在这里。</p>}
              {history.map((run) => (
                <button key={run.run_id} onClick={() => openRun(run.run_id)} disabled={pending !== null}
                  aria-pressed={detail?.run.run_id === run.run_id}>
                  <span>{descriptions[run.task_id]?.name ?? run.task_id}<small>{timeFormat.format(new Date(run.timestamp))}</small></span>
                  <span className={run.verifier_passed ? "harness-pass" : "harness-fail"}>{run.verifier_passed ? "通过" : "未通过"}</span>
                </button>
              ))}
            </section>
          </aside>

          <section className="harness-card harness-results" aria-label="运行结果" aria-busy={pending !== null}>
            {!detail ? (
              <div className="harness-empty">
                <h2>运行结果</h2>
                <p role="status">{pending === "running" ? "任务运行中，正在记录工具调用。" : "运行一个任务后，这里会显示每一步的结果。"}</p>
              </div>
            ) : (
              <>
                <header className="harness-result-head">
                  <div>
                    <h2>{descriptions[detail.run.task_id]?.name ?? detail.run.task_id}</h2>
                    <p>{detail.source === "provider" ? detail.model : "本地 Mock"} · {feedbackNames[detail.feedback]} · {detail.run.step_id} 步 · {Math.round(detail.run.latency_ms)} ms</p>
                  </div>
                  <span className={`harness-verdict ${detail.run.verifier_passed ? "harness-pass" : "harness-fail"}`}>
                    验收 {detail.verification.passed_count}/{detail.verification.total}
                  </span>
                </header>
                {detail.run.termination_reason === "environment_failure" ? (
                  <p className="harness-insight">Docker 或验收镜像未就绪，任务无法继续。</p>
                ) : detail.diagnosis.first_observed_issue && (
                  <p className="harness-insight">
                    第 {detail.diagnosis.first_observed_issue.step_id} 步遇到问题，{detail.run.verifier_passed ? "最终通过独立验收。" : "这次运行未能通过独立验收。"}
                  </p>
                )}
                <div className="harness-tabs" aria-label="结果视图">
                  {views.map((item) => <button key={item.id} onClick={() => setView(item.id)} aria-pressed={item.id === view}>{item.label}</button>)}
                </div>
                {view === "steps" && <ol className="harness-steps">
                  {detail.steps.map((step) => <li key={step.sequence}>
                    <span className="harness-step-number">{step.step_id}</span>
                    <details open={!step.tool_result.ok || undefined}>
                      <summary>
                        <span>{toolNames[step.tool_name] ?? step.tool_name}<code>{step.tool_name}</code></span>
                        <span className={step.tool_result.ok ? "harness-pass" : "harness-fail"}>{step.tool_result.ok ? "成功" : "出错"}</span>
                      </summary>
                      {step.error_message && <p className="harness-step-error">{step.error_message}</p>}
                      <pre>{JSON.stringify({ 参数: step.tool_arguments, 返回: step.tool_result }, null, 2)}</pre>
                    </details>
                  </li>)}
                </ol>}
                {view === "checks" && <ul className="harness-checks">
                  {detail.verification.checks.map((check) => <li key={check.case_id}>
                    <span><code>{check.case_id}</code>{check.regression && <small>回归</small>}</span>
                    <span className={check.passed ? "harness-pass" : "harness-fail"}>{check.passed ? "通过" : "未通过"}</span>
                  </li>)}
                </ul>}
                {view === "diff" && <div className="harness-diff">
                  {detail.diff ? <pre>{detail.diff.split("\n").map((line, index) => (
                    <span key={index} className={line.startsWith("+") ? "harness-addition" : line.startsWith("-") ? "harness-deletion" : undefined}>{line}{"\n"}</span>
                  ))}</pre> : <p className="harness-muted">这次运行没有生成代码改动。</p>}
                </div>}
              </>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}
