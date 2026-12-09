# RailHub：连接可验证的知识库

当前 Web 入口是根目录 `main.py`，它创建 `railhub_runtime.api` 的 FastAPI 应用。`/chat`、CLI 和兼容接口 `/v1/chat/completions` 使用同一个任务执行服务；`/harness` 展示这些任务的真实记录。原 `agent_harness/` 编程实验仍是另一套功能，它的模型凭据不能代替聊天模型凭据。

这份指南描述根目录 RailHub 的知识库接入。运行模式为本机单用户，服务绑定 `127.0.0.1`；`session_id` 是会话标识，不是身份验证。不要直接把这个版本作为远程多用户服务发布。

## 1. 先判断阻塞发生在哪里

在仓库根目录执行：

```bash
python -m railhub_runtime status
```

此命令只读配置和现有 SQLite 元数据，不调用模型、不计算 embedding、不创建 collection，也不通过启动 Chroma 来“检查”旧数据库。退出码 `0` 表示本地检索前置条件满足；退出码 `2` 表示仍有阻塞，JSON 中包含具体错误。

服务启动后也可以使用：

```bash
curl http://127.0.0.1:4000/health/live
curl http://127.0.0.1:4000/health/ready
curl http://127.0.0.1:4000/api/knowledge/status
```

`/health/live` 只表示 Web 进程活着。`/health/ready` 还检查聊天模型配置和知识库本地前置条件，阻塞时返回 HTTP 503。知识库状态分别提供：

| 字段 | 含义 |
|---|---|
| `collection_count` | 从当前配置指定的 SQLite collection 读取到的实际记录数 |
| `embedding_identity` | `verified` 表示建库 manifest 与该 collection、语料和当前 embedding 配置匹配；否则为 `unverified` |
| `index_ready` | 现有非空索引有匹配的建库记录和可读取文本 |
| `capabilities.metadata_read` | 可以读取索引元数据 |
| `capabilities.vector_search` | 本地向量查询前置条件通过；不代表远程 embedding 服务已经实测成功 |
| `capabilities.rerank` | 已检查的 BGE 本地前置条件，或者明确的 `disabled` |
| `ready` | 当前启用的整个检索链路的本地前置条件通过 |
| `provider_probe` | `not_performed`：健康检查不会偷偷发起付费 provider 请求 |

即使 `ready=true`，远程 API 凭据权限、网络、配额，以及 BGE 实际加载和推理仍需要一次真实运行验证。状态会明确保留这个范围，不把配置检查写成真实问答通过。

常见阻塞及正确处理：

| 错误 | 处理 |
|---|---|
| `KNOWLEDGE_SOURCE_UNAVAILABLE` | 配置的目录或 SQLite 文件不存在；确认数据来源或在新目录建库 |
| `COLLECTION_NOT_FOUND` | 指定 collection 不存在；查看实际数据来源，不能把运行时改成 `get_or_create_collection` 来掩盖问题 |
| `KNOWLEDGE_BASE_EMPTY` | 当前 collection 是 0 条记录；这与“问句没有命中”是不同问题 |
| `EMBEDDING_IDENTITY_UNVERIFIED` | 建库来源未知，或 manifest 未绑定/已失效；需要原始建库记录，或用授权原文重建独立索引 |
| `EMBEDDING_MISMATCH` | 有可信建库身份，但当前查询配置与它不同；对照 `different_fields` 修正配置 |
| `EXECUTION_MODE_MISMATCH` | 建库记录属于另一种运行模式；合成测试索引不能改个运行配置就充当真实知识库 |
| `CHROMA_DEPENDENCY_UNAVAILABLE` | 只装了轻量运行依赖，尚未安装 Chroma |
| `CHROMA_VERSION_MISMATCH` | 安装的 Chroma 与建库记录版本不同；在隔离环境使用对应版本，或显式迁移副本 |
| `EMBEDDING_NOT_CONFIGURED` | embedding provider 凭据缺失 |
| `RERANKER_DEPENDENCY_UNAVAILABLE` | 启用了 BGE，但本地缺少依赖 |
| `RERANKER_WEIGHTS_UNAVAILABLE` / `RERANKER_TOKENIZER_UNAVAILABLE` | BGE 模型或 tokenizer 的本地文件不完整 |

**“身份未知”与“身份不一致”分开处理。** 1024/1536 等维度相同，不能证明是同一个 embedding 模型。查询阶段不能把当前环境变量抄成 manifest，再宣称原索引已验证。

## 2. 安装对应的依赖层

建议使用 Python 3.12 的隔离虚拟环境；验证环境使用 Python 3.12。先安装轻量 Web、SQLite 任务存储、HTTP provider 适配所需依赖：

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-runtime.txt
```

这个依赖层可以启动聊天和监控页面、查看空库诊断、运行不需要真实模型的检查；它不包含 Chroma 或 BGE 模型。Web 栈固定为 FastAPI `0.115.8`、Pydantic `2.10.6`、HTTPX `0.28.1`（含 SOCKS 代理支持），兼容当前 API 与测试客户端。

`requirements-runtime.lock.txt` 固定已验证环境的解析版本，包含用于真实本地索引测试的 Chroma，不含实际 BGE 权重。需要复现这套环境时使用：

```bash
python -m pip install -r requirements-runtime.lock.txt
```

`requirements.txt` 包含更完整的旧 RAG、文档解析和 BGE 依赖，并复用轻量运行依赖。Chroma 固定 `0.5.5`，NumPy 固定 `1.26.4`，PostHog 固定 `3.25.0`，避免对应旧版 API 与新版传递依赖冲突。两个 Chroma 客户端都显式关闭匿名遥测。完整依赖中的 Torch 以及实际模型权重不包含在轻量安装或 fixture 验证结论里。

```bash
python -m pip install -r requirements.txt
```

安装依赖不会产生真实知识资料，也不会修复一个缺少建库来源的旧索引。

## 3. 配置模型与独立索引

复制 `.env.example` 到 `.env`，填写你有权使用的 provider 凭据。`Settings.from_env` 读取仓库根目录的 `.env`，然后用进程环境覆盖；不会把 `.env` 写入进程全局。运行快照不保存 API key，也不保存 URL 中的认证信息和 query 参数。

关键配置如下：

| 变量 | 用途 |
|---|---|
| `OPENAI_API_BASE` / `OPENAI_API_KEY` / `OPENAI_CHAT_MODEL` | 聊天模型的实际 Chat Completions 工具调用接口 |
| `OPENAI_MAX_OUTPUT_TOKENS` / `OPENAI_MAX_TOKENS_PARAMETER` | 显式输出 token 预算，默认 2048；请求字段选择 `max_completion_tokens` 或旧兼容网关需要的 `max_tokens`，实际值随运行快照保存 |
| `OPENAI_TEMPERATURE` | 可选的 0–2 采样温度；留空时不发送该参数，快照记录 `null`，表示未知的 provider 默认值，不能当作固定温度复现实验 |
| `OPENAI_EMBEDDING_API_BASE` / `OPENAI_EMBEDDING_API_KEY` | embedding 端点和凭据；留空时分别回退到聊天端点和凭据 |
| `OPENAI_EMBEDDING_PROVIDER` / `OPENAI_EMBEDDING_MODEL` / `OPENAI_EMBEDDING_REVISION` | 建库与查询必须一致的 provider、模型及可用的版本标识；不要填写并未验证的版本 |
| `OPENAI_EMBEDDING_DIMENSIONS` | 可选的 API dimensions 参数；留空时记录建库 API 实际返回的维度，查询向量仍逐次校验 |
| `EMBEDDING_QUERY_PREFIX` / `EMBEDDING_DOCUMENT_PREFIX` | 按模型要求分别应用的 query/document 前缀 |
| `EMBEDDING_NORMALIZE` | 是否对向量执行 L2 归一化；建库与查询使用同一实现 |
| `CHROMADB_DIRECTORY` / `CHROMADB_COLLECTION_NAME` | 当前运行绑定的本地知识库目录和 collection |
| `RAILHUB_INDEX_MANIFEST` | 可选 manifest 路径；默认是索引目录下 `<collection>.manifest.json` |
| `RAG_RERANKER_ENABLED` / `RAG_RERANKER_MODEL` | 是否启用 BGE，以及本地模型目录或已经缓存的模型 ID |
| `RAILHUB_RUNTIME_DB` | 保存会话、运行、事件、证据、checkpoint 和测试结果的任务数据库；与 Chroma 分开 |
| `RAILHUB_EXECUTION_MODE` | 正常使用设为 `live`；仅隔离测试可以使用 `fixture` 或 `mock`，不替换真实 provider |

配置中的相对知识库路径和任务数据库路径相对仓库根目录解析。运行预算由 `.env.example` 中的 `RAILHUB_MAX_MODEL_TURNS`、`RAILHUB_MAX_TOOL_CALLS`、`RAILHUB_RUN_TIMEOUT_SECONDS`、`RAILHUB_TOOL_TIMEOUT_SECONDS`、`RAILHUB_MAX_ATTEMPTS`、`RAILHUB_CONTEXT_CHAR_BUDGET` 控制；当前默认分别为 8、12、120 秒、30 秒、2 次和 24000 字符。

## 4. 从授权原文建立新索引

保留旧索引原件。原始 collection 即使是空库也可能属于别的 Chroma schema；本工具不会直接迁移或修补它。对未知来源的非空旧库，复制整个目录只保留了原数据，并不会建立可信 embedding 身份。

把 `.env` 中的 `CHROMADB_DIRECTORY` 指向尚不存在的新目录，例如示例中的 `local_state/knowledge_v1`，配置 collection 和真实 embedding 模型。使用现有 CLI 的位置参数提供本地文件：

```bash
python vectorSaveTest.py input/manual.txt input/report.pdf input/catalog.csv
```

没有 `--index-dir`、`--model` 或自动发现私有库的隐藏参数；路径与模型来自同一份 Settings。TXT/CSV 可直接解析；PDF 还需要 `PyPDF2`。没有可提取文本时会明确失败，不创建“成功导入 0 条”的假记录。

本次 ingestion 会：

1. 从提供的文件提取实际文本，保留文件名、真实 PDF 页码或 CSV 行号，将较长文本分块。
2. 使用与查询一致的 embedding 实现，每个批次调用一次 provider；不重复计算全部文档，也不重复插入随机 ID。
3. 根据来源、分块序号和内容哈希生成稳定 ID。重复导入相同内容不会增加相同 chunk；有变化的文件作为新来源版本保留，旧版本不会被静默删除。
4. 完成写入后读取当前 collection 的实际记录，生成包含模型身份、实际维度、Chroma 版本、运行模式和语料绑定的 manifest。
5. 把 manifest 的规范 JSON 哈希写入该 collection 的 metadata，并原子替换 manifest 文件。

语料绑定包括 collection UUID/name/count，以及按 chunk ID 排序的实际 `chunk_id`、文本、业务 metadata 的内容哈希。它能发现文本、来源、ID 或 collection 被替换；它不声称是远端模型权重或每个 HNSW 浮点数的密码学认证。建库过程中断、文件与数据库绑定不一致时，运行时会拒绝查询，不能通过“重新生成当前配置 manifest”来绕过。

只有由该共享 embedding 路径建立并验证的非空索引可以追加。需要导入其他来源的索引时，先确认原始 embedding 和完整持久化文件；未知库应以授权原文建立另一份索引。不得把私有资料、凭据、原始库或机器专用路径提交进仓库。

## 5. 明确选择是否启用 BGE

`.env.example` 显式设置 `RAG_RERANKER_ENABLED=false`，适合先打通真实向量检索。此时 trace 不会伪造 rerank 事件，结果保留 Chroma 原始距离、分数方向、ID、来源和排序。

需要 BGE 时，安装对应依赖并在运行前提供完整的模型及 tokenizer 本地文件，将 `RAG_RERANKER_MODEL` 指向本地模型目录，设置 `RAG_RERANKER_ENABLED=true`。也可以使用已完整缓存的 `BAAI/bge-reranker-large`。

运行时采用 `local_files_only=True`，不会在第一条用户问题里自动下载大模型。健康检查只读本地依赖/cache 文件，不加载整套模型；缺少依赖、权重、tokenizer 或只有 Git LFS 指针时，`ready` 为 false。真正推理仍采用 lazy load，首次加载会受工具超时预算约束；根据设备实际性能调整预算。rerank 失败会返回明确错误，不会悄悄跳过后声称成功。

## 6. 进行真实检索与问答验证

先执行 `status`，再启动服务器：

```bash
python -m railhub_runtime status
python -m uvicorn main:app --host 127.0.0.1 --port 4000
```

在第二个终端执行一个你确认应该被资料支持的问题：

```bash
python -m railhub_runtime --api http://127.0.0.1:4000 probe "your corpus-specific question" --top-k 5
python -m railhub_runtime --api http://127.0.0.1:4000 run "your corpus-specific question" --wait
```

如果你的服务器使用 4001，就同时调整浏览器地址和 CLI `--api`。`probe` 实际调用 embedding 和 Chroma，必要时调用 BGE；`run` 让模型自主选择已注册的只读工具，并记录模型轮次、工具参数、证据和结果。`/harness` 可以查看该 run 的 trace、证据与任务后检查。不能把单独 `probe` 成功说成模型已经正确回答，也不能把引用格式检查说成语义事实验证。

对于 “Who is Professor Xiang Liu?”，只有当前配置的索引实际包含可追溯资料、embedding 身份验证通过、真实 provider 可用，并且实际检索与回答都成功后，才能报告这个案例通过。当前交付未取得可验证的 `railPaper` 资料库和真实 provider 凭据；不预置教授资料或 118 个片段的假 fixture，不把已有合成测试当成该人物问题的验收结论。

已实现的离线验证使用明确的合成文本和 deterministic embedding，覆盖真实本地 Chroma 的写入、manifest 绑定、重开和向量查询，以及 HTTPX mock transport 的真实 SSE 解析和工具调用分片组装。它验证程序机制，真实私有语料的召回质量与模型答案仍须按上述步骤单独验收。
