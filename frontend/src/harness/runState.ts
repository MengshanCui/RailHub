import type { Run, RunEvent } from "./api";

export function confirmedTerminal(run: Pick<Run, "status" | "terminal_seq"> | null, cursor: number) {
  return !!run && ["completed", "failed", "cancelled", "interrupted"].includes(run.status)
    && typeof run.terminal_seq === "number" && run.terminal_seq > 0 && cursor >= run.terminal_seq;
}

/** Persisted sequence numbers are the only event ordering and deduplication key. */
export function mergeEvents(current: RunEvent[], incoming: RunEvent[], runId: string): RunEvent[] {
  const events = new Map<number, RunEvent>();
  for (const event of [...current, ...incoming]) {
    if (event.run_id === runId && Number.isInteger(event.seq) && event.seq > 0) events.set(event.seq, event);
  }
  return [...events.values()].sort((a, b) => a.seq - b.seq);
}

/** A restarted generation replaces its unfinished draft; it never appends to it. */
export function deriveAnswer(events: RunEvent[]) {
  let generation: string | null = null;
  let text = "";
  let final = false;
  for (const event of events) {
    if (event.type === "model.started" && typeof event.payload?.generation_id === "string") {
      generation = event.payload.generation_id; text = ""; final = false;
      continue;
    }
    if (event.type !== "answer.delta" && event.type !== "answer.final") continue;
    const payload = event.payload ?? {};
    const id = String(payload.generation_id ?? (event.type === "answer.final" ? generation : null) ?? event.step_id ?? `attempt-${event.attempt ?? 1}`);
    if (id !== generation) { generation = id; text = ""; final = false; }
    if (event.type === "answer.delta") {
      const delta = payload.delta ?? payload.text ?? payload.content;
      if (typeof delta === "string") text += delta;
    } else {
      const answer = payload.answer ?? payload.text ?? payload.content;
      if (typeof answer === "string") text = answer;
      final = true;
    }
  }
  return { generation, text, final };
}

/** Incremental SSE parser: supports named events, CRLF, split chunks and comments. */
export class SseParser {
  private buffer = "";
  private data: string[] = [];
  private event = "message";
  private id = "";
  constructor(private emit: (frame: { event: string; id: string; data: string }) => void) {}
  push(chunk: string) {
    this.buffer += chunk;
    let newline: number;
    while ((newline = this.buffer.indexOf("\n")) !== -1) {
      let line = this.buffer.slice(0, newline);
      this.buffer = this.buffer.slice(newline + 1);
      if (line.endsWith("\r")) line = line.slice(0, -1);
      if (line === "") {
        if (this.data.length) this.emit({ event: this.event, id: this.id, data: this.data.join("\n") });
        this.data = []; this.event = "message";
      } else if (!line.startsWith(":")) {
        const colon = line.indexOf(":");
        const field = colon === -1 ? line : line.slice(0, colon);
        let value = colon === -1 ? "" : line.slice(colon + 1);
        if (value.startsWith(" ")) value = value.slice(1);
        if (field === "data") this.data.push(value);
        if (field === "event") this.event = value;
        if (field === "id" && !value.includes("\0")) this.id = value;
      }
    }
  }
}
