import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, errorMessage, Evaluation } from "./api";
import { ErrorNotice, EvaluationView, RunLink } from "./components";

export default function EvaluationPage() {
  const { evaluationId } = useParams();
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const value = await api<Evaluation>(`/api/evaluations/${encodeURIComponent(evaluationId ?? "")}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setEvaluation(value); setError("");
        if (["running", "queued"].includes(value.status)) timer = setTimeout(() => void load(), 1500);
      } catch (cause) { if (!controller.signal.aborted) setError(errorMessage(cause)); }
    };
    setEvaluation(null); void load();
    return () => { controller.abort(); if (timer) clearTimeout(timer); };
  }, [evaluationId, revision]);
  return <><div className="ws-page-heading"><div><p className="ws-eyebrow">EVALUATION RECORD</p><h1>评测记录</h1><p>检查已保存的运行结果；此页面不会重新生成回答。</p></div><button className="ws-button" onClick={() => setRevision((value) => value + 1)}>刷新</button></div><ErrorNotice error={error} /><section className="ws-card ws-panel">{evaluation ? <><p className="ws-panel-intro">对应运行：<RunLink id={evaluation.run_id} /></p><EvaluationView evaluation={evaluation} /></> : <p className="ws-muted">正在读取评测记录…</p>}</section></>;
}
