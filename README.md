# RailHub · Rutgers Rail RAG + task Harness

RailHub keeps the Rutgers Rail Program website and document assistant in one application. **`/chat` is the daily task input. `/harness` observes the very same runs.** A durable backend executes actual model tool calls, retrieves evidence from a verified Chroma collection, records each step, and saves answers and evaluations separately.

The repository contains code, not the private railPaper corpus or API credentials. An empty or unavailable index produces a recorded diagnostic failure. Successful fixture tests do not establish a successful live Xiang Liu answer.

## Start the application

Python 3.12 and Node are used by the verification environment. The local worker uses a POSIX file lock; use Linux, macOS, or WSL. Run one Uvicorn worker.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-runtime.txt
npm --prefix frontend ci
npm --prefix frontend run build
cp .env.example .env
python -m uvicorn main:app --host 127.0.0.1 --port 4001
```

Open [Chat](http://127.0.0.1:4001/chat), [Harness](http://127.0.0.1:4001/harness), or [knowledge diagnostics](http://127.0.0.1:4001/harness/knowledge). The application loads the repository `.env` without mutating process-wide environment variables. Process settings take precedence.

This lightweight installation can launch the website, persist tasks, and explain missing dependencies or data. Configure an actual tool-capable `OPENAI_CHAT_MODEL`, provider credentials and an authorized knowledge index before expecting factual answers. `.env.example` explicitly disables BGE until local weights are installed.

To reproduce the tested Web + Chroma environment, install `requirements-runtime.lock.txt`. To enable the retained LangChain examples, document parsing and BGE libraries, install `requirements.txt`; BGE weights are a separate local prerequisite. See [knowledge setup](docs/knowledge_setup.md) before opening or rebuilding an old index.

For frontend development:

```bash
# Set RAG_API_ORIGIN=http://127.0.0.1:4001 in frontend/.env.local,
# then run Vite; /api, /health and the legacy chat route are proxied.
npm --prefix frontend run dev
```

The standalone application is **localhost, single user**. The separate [Check-on-Track source export](check-on-track/) retains its existing account, file and chat code; its account system is not mounted into this new root runtime. Do not treat a session ID as authentication or publish this local deployment as a multi-user service.

## What is connected

| Route | Function |
|---|---|
| `/chat` | Submit one task, see its status/answer/evidence, cancel execution, follow the exact run ID |
| `/harness` | Paginated persisted runs and filters |
| `/harness/runs/:run_id` | Real event timeline, saved evidence/artifacts, configuration, checks, cancellation and eligible resume |
| `/harness/tests` | Fixed planned test cases and actual execution/evaluation progress |
| `/harness/compare` | Version differences, valid paired grades, incomplete/ungraded/error cases |
| `/harness/knowledge` | Read-only source diagnosis and explicit retrieval probes |
| `/harness/evaluations/:evaluation_id` | Independent saved-output evaluation record |
| `/harness/code-tasks` | The retained, separately labelled coding-maintenance benchmark |

The model can request `search_rail_docs` and `read_document`. Server-side schemas, access bounds, budgets and retry policy control execution. There is no arbitrary shell/SQL/edit tool in daily chat. No station lookup is registered without a real structured source.

History reads and SSE reconnections only read SQLite. A rerun creates a new `run_id` and a fresh session, linked through `parent_run_id`, so the previous answer is not fed back as new context. Resume keeps the same run only when its code/config/corpus/checkpoint and session are compatible. The total execution deadline includes downtime.

## Verify data before an answer

```bash
python -m railhub_runtime status
# Ingest only approved source documents into a new independently configured directory:
python vectorSaveTest.py input/approved-document.txt
python -m railhub_runtime status
python -m railhub_runtime --api http://127.0.0.1:4001 probe "Who is Professor Xiang Liu?"
python -m railhub_runtime --api http://127.0.0.1:4001 run   "Who is Professor Xiang Liu?" --wait
```

Ingestion and retrieval use the same Settings and embedding preprocessing. The ingester writes a manifest bound to the actual collection identity and corpus. Unknown embedding provenance is blocked; equal vector dimensions are insufficient. An old foreign index is never silently upgraded or assigned the current model as invented provenance. Keep original data and complete storage snapshots before explicit maintenance.

The upload endpoint `POST /api/files/input` still accepts PDF/TXT/CSV files. Its response says `indexed:false`: receiving a file and building a verified index are separate operations.

## Execution and evaluation semantics

`queued`, `running`, `cancelling`, `completed`, `failed`, `cancelled` and `interrupted` describe execution. A completed answer has an outcome such as `answered`, `insufficient_evidence`, `needs_clarification` or `partial`. Completion does not mean correctness was graded.

Evaluation states are `not_evaluated`, `queued`, `running`, `completed` and `error`. No score means `null`. Runtime failures and grader errors stay separate. Mechanical checks validate recorded execution and citation IDs; they do not determine semantic evidence support or answer accuracy. Curated deterministic rubrics can test explicitly annotated assertions, with their limits shown in the report. An LLM judge is not enabled.

The built-in diagnostic suite contains three actual request prompts and **no gold accuracy labels**. The railPaper acceptance suite remains unavailable until an authorized corpus and independently annotated cases are installed. Import a curated suite with:

```bash
python -m railhub_runtime import-suite /path/to/approved-suite.json
python -m railhub_runtime --api http://127.0.0.1:4001 batch SUITE_ID
python -m railhub_runtime --api http://127.0.0.1:4001 compare BASELINE_ID CANDIDATE_ID
```

A batch freezes case content hashes and the complete plan before execution. Unstarted cases keep null run/evaluation IDs. Reports show a conditional pass rate only for graded cases, alongside coverage and all execution errors and unfinished cases. Comparisons never substitute a missing grade with zero.

## Compatibility and durable storage

The public entrypoint remains `main:app`. `POST /v1/chat/completions` still accepts `input`, `session_id`, and `stream`; nonstream responses keep `message` and add `run_id`, outcome and citations. Its legacy stream retains newline-delimited completion JSON. The new monitor uses standard named SSE at `/api/runs/{id}/events`. Both adapters use one RunService; they never execute the same accepted request twice.

The runtime database is configured by `RAILHUB_RUNTIME_DB` and is separate from Chroma. It stores sessions, messages, runs, events, checkpoints, artifacts, evidence, configuration snapshots, evaluation inputs and fixed test plans. Final answers, final state, the terminal event and `terminal_seq` publish atomically. A worker lock prevents a second executor from interrupting healthy tasks. New sessions use this database; old `session_memory/*.json` files are retained, but automatic migration of their inconsistent legacy result strings is not implemented.

The retained coding benchmark uses its original `/api/harness/*`, `agent_harness/`, `benchmark/` and Docker checks. Its Mock data is explicitly marked and is never substituted into daily knowledge tasks.

## Tests and actual evidence

```bash
python -m unittest discover -s tests -v
npm --prefix frontend run test:harness
npm --prefix frontend run build
# Optional, requires installed RAG libraries and real local BGE weights:
RAIL_RAG_REGRESSION=1 python -m unittest tests.test_rag_integration -v
```

The opt-in BGE regression uses synthetic approved test documents and an injected provider; it tests local BGE integration, not live factual knowledge. The default suite includes real Chroma persistence/query with deterministic fixture embeddings, provider protocol fixtures, and a real child-process SIGKILL/restart/resume test. Those scopes are reported explicitly.

To capture reproducible real HTTP diagnostics without a paid model call:

```bash
python scripts/capture_runtime_evidence.py --launch-local --keyless   --output experiments/local/http-diagnostics.json
```

This launches actual `main:app`, submits and records requests, reads saved history and SSE, evaluates saved outputs, reruns into a new record and compares two diagnostic batches. It does not fabricate a successful answer. Without `--keyless`, configured providers really run.

- [Implementation audit and validation report](docs/harness_implementation_report.md)
- [Chinese UI and manual acceptance guide](docs/harness_user_guide.md)
- [Knowledge setup and provenance](docs/knowledge_setup.md)
- [Recorded HTTP diagnosis](docs/evidence/runtime-http.json)
- [Original empty-index copy diagnosis](docs/evidence/empty-index-http.json)
- [Python test report](docs/evidence/python-tests.xml)
- [Frontend event-state tests](docs/evidence/frontend-tests.txt)

Keep credentials, personal sessions, private source documents and vector storage out of Git. Public evidence in this repository contains only approved diagnostic prompts and clearly labelled fixture tests. Lab content and images retain their original attribution.
