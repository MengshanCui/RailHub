import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, errorMessage, Run, RunEvent, terminalEventTypes, TracePage } from "./api";
import { confirmedTerminal, deriveAnswer, mergeEvents, SseParser } from "./runState";

export type ConnectionState = "loading" | "live" | "reconnecting" | "closed" | "error";

function pause(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    const finish = () => { clearTimeout(timer); signal.removeEventListener("abort", finish); resolve(); };
    const timer = setTimeout(finish, ms);
    signal.addEventListener("abort", finish, { once: true });
    if (signal.aborted) finish();
  });
}

export function useRun(runId?: string | null, initialRun?: Run | null) {
  const [run, setRun] = useState<Run | null>(initialRun ?? null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [connection, setConnection] = useState<ConnectionState>("loading");
  const [error, setError] = useState("");
  const generationRef = useRef(0);
  const [revision, setRevision] = useState(0);
  const reconnect = useCallback(() => setRevision((value) => value + 1), []);
  const refresh = useCallback(async () => {
    if (!runId) return null;
    const currentGeneration = generationRef.current;
    const next = await api<Run>(`/api/runs/${encodeURIComponent(runId)}`);
    if (currentGeneration === generationRef.current) setRun(next);
    return next;
  }, [runId]);

  useEffect(() => {
    const controller = new AbortController();
    generationRef.current += 1;
    const signal = controller.signal;
    setEvents([]); setError(""); setConnection("loading");
    setRun(initialRun?.run_id === runId ? initialRun ?? null : null);
    if (!runId) { setConnection("closed"); return () => controller.abort(); }
    let cursor = 0;
    let sawTerminal = false;
    let latest: Run | null = null;
    let attempts = 0;
    let metadataRequest = 0;
    let metadataPublished = 0;

    const updateRun = async () => {
      const request = ++metadataRequest;
      const value = await api<Run>(`/api/runs/${encodeURIComponent(runId)}`, { signal });
      if (!signal.aborted && request >= metadataPublished) { metadataPublished = request; latest = value; setRun(value); }
      return value;
    };
    const receive = (incoming: RunEvent[]) => {
      const valid = incoming.filter((event) => event.run_id === runId && Number.isInteger(event.seq) && event.seq > 0).sort((a, b) => a.seq - b.seq);
      if (!valid.length || signal.aborted) return;
      cursor = Math.max(cursor, ...valid.map((event) => event.seq));
      setEvents((current) => mergeEvents(current, valid, runId));
      for (const event of valid) {
        if (terminalEventTypes.has(event.type)) sawTerminal = true;
        if (["run.started", "run.resumed", "run.resume_requested"].includes(event.type)) sawTerminal = false;
        const status = event.type === "run.started" || event.type === "run.resumed" ? "running"
          : event.type === "run.resume_requested" ? "queued"
          : event.type === "run.cancel_requested" ? "cancelling"
          : terminalEventTypes.has(event.type) ? event.type.slice(4) : null;
        if (status) setRun((current) => current ? { ...current, status } : current);
      }
      if (valid.some((event) => event.type === "tool.completed")) void updateRun().catch(() => undefined);
    };
    const readHistory = async () => {
      let more = true;
      while (more && !signal.aborted) {
        const page = await api<TracePage>(`/api/runs/${encodeURIComponent(runId)}/trace?after_seq=${cursor}&limit=500`, { signal });
        const previous = cursor;
        receive(page.items ?? []);
        more = page.has_more;
        if (more && cursor <= previous) throw new Error("事件游标没有前进，无法继续读取执行记录。");
      }
    };
    const observe = async () => {
      try {
        await Promise.all([updateRun(), readHistory()]);
        if (signal.aborted) return;
        // Only close after the persisted terminal sequence has been consumed.
        const stored = sawTerminal ? await updateRun() : latest as Run | null;
        if (stored) setRun(stored);
        if (confirmedTerminal(stored, cursor)) {
          setConnection("closed"); return;
        }
        sawTerminal = false;
      } catch (cause) {
        if (signal.aborted) return;
        setError(errorMessage(cause)); setConnection("error"); return;
      }

      while (!signal.aborted && !sawTerminal) {
        let reader: ReadableStreamDefaultReader<Uint8Array> | null = null;
        try {
          setConnection(attempts ? "reconnecting" : "loading");
          const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/events?after_seq=${cursor}`, {
            signal, credentials: "same-origin", headers: { Accept: "text/event-stream" },
          });
          if (!response.ok || !response.body) {
            const body = await response.json().catch(() => null);
            throw new Error(errorMessage(body, `事件连接不可用（HTTP ${response.status}）。`));
          }
          setConnection("live"); setError("");
          reader = response.body.getReader();
          const decoder = new TextDecoder();
          const parser = new SseParser((frame) => {
            let event: RunEvent;
            try { event = JSON.parse(frame.data) as RunEvent; } catch { throw new Error("收到无法解析的执行事件，正在重新读取记录。"); }
            receive([event]);
          });
          while (!signal.aborted && !sawTerminal) {
            const { value, done } = await reader.read();
            if (done) { parser.push(decoder.decode()); break; }
            parser.push(decoder.decode(value, { stream: true }));
            if (sawTerminal) {
              const current = await updateRun();
              if (!confirmedTerminal(current, cursor)) sawTerminal = false;
            }
          }
          if (sawTerminal) {
            await reader.cancel().catch(() => undefined);
            await updateRun();
            setConnection("closed"); return;
          }
          if (!signal.aborted) {
            await updateRun();
            await readHistory();
            const stored = latest as Run | null;
            if (confirmedTerminal(stored, cursor)) {
              setConnection("closed"); return;
            }
            sawTerminal = false;
            throw new Error("事件连接已断开，正在从保存的位置恢复。");
          }
        } catch (cause) {
          if (signal.aborted) return;
          sawTerminal = false;
          setError(errorMessage(cause)); setConnection("reconnecting");
        } finally {
          if (reader) await reader.cancel().catch(() => undefined);
        }
        attempts += 1;
        await pause(Math.min(1500 * Math.pow(1.5, attempts - 1), 12000), signal);
      }
    };
    void observe();
    return () => controller.abort();
    // Initial metadata is only a paint optimization; the server remains authoritative.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, revision]);

  const draft = useMemo(() => deriveAnswer(events), [events]);
  return { run, events, connection, error, refresh, reconnect, draft };
}
