# RailHub · Rutgers Rail RAG

RailHub brings the Rutgers Rail Program website and its railway document assistant into one application. The React site presents research, publications, members, teaching, resources, and news. Its **Ask RailHub** page uses the FastAPI retrieval-augmented generation service to answer questions from a ChromaDB collection.

The [Check-on-Track source export](check-on-track/) contains the collaborative project with its original React client and FastAPI account, file and chat modules. The RailHub application at the repository root is the standalone RAG and Harness demo.

Use synthetic or approved documents for demos. Keep local documents, vector stores, session history, and credentials private. Lab content and images retain their original attribution.

---

## Coding Agent Harness

The harness runs small maintenance tasks against fixed snapshots of Rail RAG code. It records tool calls, independently verifies outcomes, and exports traceable candidate training records.

Open **Harness** from the RailHub homepage or visit [the local workbench](http://127.0.0.1:4000/harness) after starting the same FastAPI server. The workbench displays tool steps, verification checks, and code changes. It defaults to a local Mock. For paid runs, set `HARNESS_OPENAI_API_KEY` in `.env` (or use `HARNESS_OPENAI_API_KEY=${OPENAI_API_KEY}`), start with `--env-file .env`, and select **OpenAI** in the workbench. The runner checks Docker and the pinned local image before making a model request. Ask RailHub uses `OPENAI_API_KEY`.

~~~sh
python3 -m unittest discover -s tests -v
python3 -m agent_harness batch --config experiments/configs/mock.json \
  --output experiments/local/demo
python3 -m agent_harness dataset experiments/local/demo/runs \
  --output experiments/local/demo-data --include-mock
~~~

The standard-library Mock workflow runs on Python 3.11 or later. All generated code stays in a single task workspace. The mock verifier recognizes trusted fixtures. Production-style verification uses non-root Docker with networking disabled, mounted worker code, resource limits, and a local pinned image. Start a provider experiment only with explicit API budget authorization.

~~~sh
python3 -m pip install openai
docker pull python:3.11.11-slim-bookworm
# Set HARNESS_OPENAI_API_KEY in your shell and replace MODEL_ID.
python3 -m agent_harness run embedding-batch --source provider --model MODEL_ID \
  --authorize-provider --max-tokens 20000 --output experiments/local/provider
~~~

The token ledger stops future model calls after the reported budget is reached. Usage returned by the last call can exceed the target. An actual spending cap belongs at the provider/account level. The last run records a model claim separately from independent verification.

To pause and resume a Mock run, add --pause-after 4 on the initial run and use --resume RUN_ID with the same task, output path, model and settings. To rerun failed tasks, point batch --retry-failed at evaluation.json from the previous experiment. Give the new run a fresh output directory.

For the original application regression, install the RAG dependencies, have a local BGE checkpoint and set RAIL_RAG_REGRESSION=1 when running tests. Set RAG_RERANKER_MODEL if using a custom checkpoint directory. Build the frontend first to include the eight page routes in the check.

- [中文学习指南](docs/learning_guide.md)
- [源码审计](docs/rail_harness_audit.md)
- [系统架构](docs/architecture.md)
- [Mock 对照实验与复现](docs/experiment_report.md)
- [岗位职责对应](docs/jd_mapping.md)

## Overview

- **RAG**: Retrieval-augmented generation—uses vector search to augment LLM knowledge for domain-specific Q&A.
- **Stack**: LangChain, ChromaDB, FastAPI; pluggable Chat and Embedding models via OpenAI or OneAPI (e.g. Qwen).
- **Extras**: BGE reranking, PDF preprocessing, per-session chat memory, and streaming and non-streaming API responses.

---

## Project structure (summary)

| Path | Description |
|------|-------------|
| `frontend/` | React/TypeScript website and chat interface |
| `main.py` / `mainReranker.py` | FastAPI application, retrieval chain, and BGE reranker |
| `vectorSaveTest.py` | Document splitting, embedding, and writing to ChromaDB |
| `tools/` | PDF splitting utilities (EN/CN) |
| `input/` | Source documents (e.g. PDFs) to index |
| `chromaDB/` | Chroma vector store persistence (created after running ingest) |
| `prompt_template.txt` | Prompt template used for Q&A |

---

## Environment and dependencies

- Python 3.x; a virtual environment (e.g. Anaconda or venv) is recommended.
- Install: `pip install -r requirements.txt` (see `requirements.txt` for pinned versions).

---

## Quick start

From the repository root:

```sh
python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env` and set `CHROMADB_DIRECTORY`,
`CHROMADB_COLLECTION_NAME`, and `OPENAI_EMBEDDING_MODEL` to the index and
embedding model you used at ingestion. Set `OPENAI_EMBEDDING_API_BASE` if
embeddings use a different provider from chat. Set `RAG_RERANKER_MODEL` to a
local BGE model directory to run the reranker without downloading it.

```sh
python -m uvicorn main:app --host 127.0.0.1 --port 4000 --env-file .env
```

Open [RailHub](http://127.0.0.1:4000/) or go directly to
[Ask RailHub](http://127.0.0.1:4000/chat) or [Harness](http://127.0.0.1:4000/harness). For frontend development, keep
FastAPI running and start Vite with `npm --prefix frontend run dev`. Its dev
server proxies chat and Harness requests to FastAPI. Set `RAG_API_ORIGIN` in
`frontend/.env.local` if FastAPI runs on another origin.

### Ingestion and direct API access

The repository ships source code. For RAG questions, configure your embedding
provider in `.env` and index synthetic or approved local documents. Use the
same index settings and embedding model when serving and indexing.

```sh
python -m nltk.downloader punkt_tab  # required for English PDFs
python vectorSaveTest.py input/your-document.pdf
```

The ingester accepts PDF, TXT, and CSV paths. Use `RAG_DOCUMENT_LANGUAGE=Chinese`
for Chinese PDFs. The main service uses `OPENAI_EMBEDDING_API_BASE` and
`OPENAI_EMBEDDING_API_KEY` if embeddings need a separate endpoint.

Send a JSON request with `input`, `session_id`, and optional `stream` to
`POST /v1/chat/completions`. The website uses the JSON `message` response.

`mainMemory.py` is the optional legacy SQL-backed memory example. The main
service already supports session history.

---

## References

- LangChain: <https://python.langchain.com/docs/>
- Chroma: <https://www.trychroma.com/>
- OneAPI (unified API gateway): <https://github.com/songquanpeng/one-api>

**Note:** Do not commit real API keys, base URLs, or production config in the repo; use environment variables or local config files and add them to `.gitignore`.
