import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, errorMessage, Evidence, formatTime, KnowledgeStatus, post, ProbeResult } from "./api";
import { EmptyState, ErrorNotice, EvidenceList, JsonPanel, StatusBadge } from "./components";

const guidance: Record<string, string> = {
  KNOWLEDGE_SOURCE_UNAVAILABLE: "请核对运行进程实际连接的数据源与访问权限。数据接入完成前，依赖该知识库的问答会被阻断。",
  COLLECTION_NOT_FOUND: "请核对实际集合名称。应用不会通过创建一个替代空集合来掩盖配置问题。",
  KNOWLEDGE_BASE_EMPTY: "目标集合没有记录。需要通过维护流程接入真实原文或验证过的索引，再运行检索探针。",
  EMBEDDING_MISMATCH: "索引建库配置与查询配置不兼容。核对与索引绑定的 manifest，或从原文建立独立新索引。",
  EMBEDDING_IDENTITY_UNVERIFIED: "尚无法证明索引由哪个 embedding 配置生成。同维度不能证明兼容；核实可信 manifest 或重建独立索引后再使用向量检索。",
  NO_RELEVANT_EVIDENCE: "知识源可用，但本次查询没有找到相关证据。可以调整查询；这不表示整个集合为空。",
};
export default function Knowledge() {
  const [status, setStatus] = useState<KnowledgeStatus | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [probe, setProbe] = useState<ProbeResult | null>(null);
  const [probeQuery, setProbeQuery] = useState("");
  const [probeTime, setProbeTime] = useState<string | null>(null);
  const [probeError, setProbeError] = useState("");
  const [probing, setProbing] = useState(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    const abort = new AbortController(); setLoading(true);
    api<KnowledgeStatus>("/api/knowledge/status", { signal: abort.signal })
      .then((value) => { if (!abort.signal.aborted) { setStatus(value); setError(""); setCheckedAt(new Date().toISOString()); } })
      .catch((cause) => { if (!abort.signal.aborted) setError(errorMessage(cause)); })
      .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [revision]);

  async function runProbe(event: FormEvent) {
    event.preventDefault();
    const input = query.trim();
    if (!input || probing) return;
    controller.current?.abort(); controller.current = new AbortController();
    const signal = controller.current.signal;
    setProbing(true); setProbeError(""); setProbe(null); setProbeQuery(input); setProbeTime(null);
    try {
      const value = await post<ProbeResult>("/api/knowledge/probe", { query: input, top_k: topK }, signal);
      if (!signal.aborted) { setProbe(value); setProbeTime(new Date().toISOString()); }
    } catch (cause) {
      if (signal.aborted) return;
      setProbeError(errorMessage(cause)); setProbeTime(new Date().toISOString());
      if (cause instanceof ApiError && cause.body && typeof cause.body === "object") {
        const body = cause.body as Record<string, unknown>;
        const value = body.detail && typeof body.detail === "object" ? body.detail as Record<string, unknown> : body;
        if ("status" in value) setProbe(value as ProbeResult);
      }
    } finally { if (!signal.aborted) setProbing(false); }
  }
  const errorCode = typeof status?.error === "object" && status.error ? status.error.code : status?.status;
  const embeddingVerified = status?.embedding_verified ?? (status?.embedding_identity === "verified" ? true : status?.embedding_identity === "unverified" ? null : undefined);
  const effectiveSettings = status?.settings ?? (status ? Object.fromEntries(Object.entries(status).filter(([key]) => ["resolved_persist_path", "collection_name", "collection_id", "embedding", "embedding_identity", "chroma_version", "execution_mode", "index_manifest_id", "corpus_snapshot_id"].includes(key))) : null);
  const evidence: Evidence[] = Array.isArray(probe?.data) ? probe.data : Array.isArray(probe?.data?.evidence) ? probe.data.evidence as Evidence[] : [];
  return <>
    <div className="ws-page-heading"><div><p className="ws-eyebrow">KNOWLEDGE SOURCE</p><h1>知识库诊断</h1><p>检查当前实际连接和索引身份，再直接查看查询能够找到的片段。</p></div><button className="ws-button" onClick={() => setRevision((value) => value + 1)} disabled={loading}>{loading ? "检查中…" : "重新检查"}</button></div>
    <ErrorNotice error={error} />
    <section className="ws-card ws-panel">
      <div className="ws-section-heading"><h2>当前知识源</h2>{status && <StatusBadge status={status.ready ? "passed" : "failed"} label={status.ready ? "可用" : "未就绪"} />}</div>
      {!status ? <p className="ws-muted">{loading ? "正在读取有效配置…" : "未能读取知识源状态。"}</p> : <>
        <dl className="ws-metadata"><div><dt>实际集合</dt><dd>{status.collection_name ?? "未记录"}</dd></div><div><dt>记录数</dt><dd>{status.collection_count ?? "未记录"}</dd></div><div><dt>Embedding 身份</dt><dd>{embeddingVerified === true ? "已核对" : embeddingVerified === false ? "未通过核对" : "尚未确认"}</dd></div><div><dt>语料 / 索引版本</dt><dd className="ws-id">{status.corpus_snapshot_id ?? "未记录"}</dd></div><div><dt>状态代码</dt><dd className="ws-id">{status.status}</dd></div><div><dt>最近读取时间</dt><dd>{formatTime(checkedAt)}</dd></div></dl>
        <ErrorNotice error={status.error} />
        {errorCode && guidance[errorCode] && <p className="ws-notice">{guidance[errorCode]}</p>}
        <JsonPanel title="实际连接、Embedding 与有效配置（开发者）" value={effectiveSettings} />
        <JsonPanel title="完整诊断结果" value={status} />
      </>}
    </section>
    <section className="ws-card ws-panel">
      <h2>检索探针</h2><p className="ws-muted">只检索并查看证据，不生成聊天回答；本操作可能调用配置的 embedding / reranker。</p>
      <form className="ws-probe-form" onSubmit={runProbe}><label className="ws-field ws-grow">诊断查询<input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="例如：Who is Professor Xiang Liu?" maxLength={4000} disabled={probing} /></label><label className="ws-field">最多片段<select value={topK} onChange={(event) => setTopK(Number(event.target.value))} disabled={probing}>{[3, 5, 10].map((value) => <option key={value} value={value}>{value}</option>)}</select></label><button type="submit" className="ws-button ws-button-primary" disabled={!query.trim() || probing}>{probing ? "正在检索…" : "运行检索探针"}</button></form>
      <ErrorNotice error={probeError} />
      {probeTime && <p className="ws-muted">查询：{probeQuery} · {formatTime(probeTime)}</p>}
      {probe && <>
        <div className="ws-inline ws-panel-intro"><StatusBadge status={probe.status === "ok" ? "passed" : probe.status === "error" ? "failed" : "pending"} label={probe.status === "ok" ? "检索已完成" : probe.status === "empty" ? "本次无有效结果" : probe.status} /><span className="ws-muted">已返回 {evidence.length} 个片段</span>{probe.truncated && <span className="ws-muted">结果已按长度限制截断</span>}</div>
        <ErrorNotice error={probe.error} />
        {probe.status === "empty" && <p className="ws-notice">这次查询没有得到有效证据；本次检索为空与整个知识库为空是不同的情况。</p>}
        {evidence.length > 0 ? <EvidenceList evidence={evidence} prefix="knowledge-probe" /> : probe.status === "ok" && <EmptyState title="响应没有证据片段"><p>请检查下方真实返回结构。</p></EmptyState>}
        <JsonPanel title="数据源与检索响应" value={probe} />
      </>}
    </section>
  </>;
}
