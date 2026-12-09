// Synthetic event fixtures exercise browser transport invariants only.
// They are never loaded by the app or reported as provider evaluation results.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = readFileSync(new URL("../src/harness/runState.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext } });
const { mergeEvents, deriveAnswer, SseParser, confirmedTerminal } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`);
const event = (seq, type, payload = {}, extra = {}) => ({ run_id: "fixture-run", event_id: `fixture-run:${seq}`, seq, type, payload, timestamp: "2026-01-01T00:00:00Z", ...extra });

test("replayed and out-of-order events render once, in sequence, for the correct run", () => {
  const current = [event(1, "run.created"), event(3, "model.started")];
  const result = mergeEvents(current, [event(3, "model.started"), event(2, "run.started"), event(4, "tool.started", {}, { run_id: "another-run" }), event(-1, "invalid")], "fixture-run");
  assert.deepEqual(result.map((item) => item.seq), [1, 2, 3]);
});

test("a resumed generation replaces an unfinished answer immediately", () => {
  const history = [event(1, "model.started", { generation_id: "g1" }), event(2, "answer.delta", { generation_id: "g1", delta: "Old unfinished answer" }), event(3, "run.interrupted"), event(4, "run.resume_requested"), event(5, "model.started", { generation_id: "g2" })];
  assert.equal(deriveAnswer(history).text, "");
  assert.equal(deriveAnswer([...history, event(6, "answer.delta", { generation_id: "g2", delta: "New answer" })]).text, "New answer");
});

test("saved final answer replaces streaming draft even without a generation id", () => {
  const result = deriveAnswer([event(1, "answer.delta", { generation_id: "g1", delta: "Draft" }), event(2, "answer.final", { answer: "Validated final [S1]" })]);
  assert.equal(result.text, "Validated final [S1]");
  assert.equal(result.final, true);
  assert.equal(result.generation, "g1");
});

test("named SSE events survive split CRLF chunks and ignore keepalive comments", () => {
  const received = [];
  const parser = new SseParser((frame) => received.push(frame));
  const wire = `: keep-alive\r\n\r\nid: fixture-run:1\r\nevent: tool.completed\r\ndata: ${JSON.stringify(event(1, "tool.completed"))}\r\n\r\n`;
  for (let i = 0; i < wire.length; i += 3) parser.push(wire.slice(i, i + 3));
  assert.equal(received.length, 1);
  assert.equal(received[0].event, "tool.completed");
  assert.equal(received[0].id, "fixture-run:1");
  assert.equal(JSON.parse(received[0].data).seq, 1);
});

test("SSE joins multiple data lines and does not emit a half-written frame", () => {
  const received = [];
  const parser = new SseParser((frame) => received.push(frame));
  parser.push('event: custom\ndata: {"seq":7,\ndata: "ok":true}\n');
  assert.equal(received.length, 0);
  parser.push("\n");
  assert.deepEqual(JSON.parse(received[0].data), { seq: 7, ok: true });
});

test("historical interrupted event cannot close a resumed running task", () => {
  assert.equal(confirmedTerminal({ status: "running", terminal_seq: null }, 18), false);
  assert.equal(confirmedTerminal({ status: "queued", terminal_seq: 9 }, 18), false);
});

test("terminal metadata cannot close transport before terminal sequence is consumed", () => {
  assert.equal(confirmedTerminal({ status: "completed", terminal_seq: 12 }, 11), false);
  assert.equal(confirmedTerminal({ status: "completed", terminal_seq: 12 }, 12), true);
  assert.equal(confirmedTerminal({ status: "cancelled", terminal_seq: 7 }, 9), true);
  assert.equal(confirmedTerminal({ status: "failed", terminal_seq: null }, 9), false);
});
