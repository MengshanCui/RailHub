# RailHub Harness 实施审查与验证报告

验证时间：2026-12-08T19:00:11.063000-05:00（America/New_York）
审查基线：`2ede8b811b7453c65e96d29bfa754c3a66002f8f`
交付分支：`feat/railhub-runtime-monitor`

## 结论与验证范围

已在实际 RailHub 仓库增量实现 `/chat → RunService → Runtime → model/tools → durable events`，并将 `/harness` 接到同一运行记录。交付包括代码、兼容接口、索引预检、持久化监控、单次检查、固定批次、结果对比、文档与可复现诊断。

**尚未完成真实 railPaper / Xiang Liu 问答的成功端到端验收。** 当前没有目标私有语料、可核对的原索引 embedding 建库记录及实际 provider 凭据。浏览器运行包也不可用；页面构建、事件状态逻辑和 HTTP 路由验证均不能代替浏览器点击验证。

本报告将实际无凭据诊断、真实 Chroma 的合成语料测试、注入的模型/embedding 协议测试，以及未运行的外部依赖验收分开列出。

## 1. 实际入口、已有实现与依赖审查

- 审查对象是 `MengshanCui/RailHub` 的根应用，入口为 `uvicorn main:app`。原根目录 `main.py` 提供网页、`/v1/chat/completions` 和上传；`check-on-track/` 是另外保留的协作项目导出。
- 原 `/chat` 直接执行 LangChain retrieval chain；原 `/harness` 是带 Mock/Docker verifier 的代码维护实验。两者原先没有共享问答 run。代码实验现在保留在 `/harness/code-tasks` 和原 `/api/harness/*`。
- 原聊天把历史拼入检索 query，模型响应完成后再分行模拟流；新实现分别保存会话、模型观察、当前输入和查询，流事件由实际执行产生。
- 保留 FastAPI、React/Vite、Chroma 和 BGE 重排实现。BGE 改为惰性、本地加载及结构化结果，旧 `format_docs` 包装仍可调用。查询不再通过 `get_or_create_collection` 静默建空库。
- 修正原入库重复 embedding/写入路径。新入库使用稳定片段 ID，写后生成与 collection UUID、名称、正文/metadata 内容及 count 绑定的 manifest；重复导入保持幂等。
- Web 测试客户端实际需要较新的 Starlette；Web 栈调整至 FastAPI 0.115.8、Pydantic 2.10.6、HTTPX 0.28.1（SOCKS 支持）。保留 Chroma 0.5.5，约束 NumPy 1.26.4、PostHog 3.25.0，避免实际观察到的旧 API 不兼容。
- 移除未被活动 reranker 使用、且与原 huggingface-hub 版本冲突的 sentence-transformers 2.2.2。完整 BGE/Torch 安装和真实模型权重没有被轻量验证冒充为已验证。

`requirements-runtime.txt` 是轻量依赖；`requirements-runtime.lock.txt` 是本次 Python 3.12 已解析且通过检查的 Web/Chroma/测试环境；`requirements.txt` 保留完整旧 RAG 与 BGE 依赖。`pip check` 通过。前端沿用 package-lock，TypeScript/Vite 构建通过。

## 2. 改动模块与职责

| 文件或目录 | 已实现的职责 |
|---|---|
| `main.py`、`railhub_runtime/api.py` | 应用装配、新任务 API、同源本机权限边界、旧聊天协议适配、上传与 SPA 路由 |
| `settings.py`、`model.py` | 不含密钥的冻结配置；实际工具调用及 SSE；实际采样/token 参数与版本记录 |
| `knowledge.py`、`mainReranker.py`、`vectorSaveTest.py` | 只读预检、可信索引身份、结构化检索/重排、只读原文、独立建库 |
| `store.py` | SQLite 队列、事件序号、会话、观察、证据、快照、检查点、原子终态 |
| `runtime.py`、`tools.py`、`worker.py` | 单 Agent 工具循环、参数/来源验证、预算、重试、取消、独占 worker、恢复 |
| `evaluation.py` | 不重新生成回答的检查、不可变评测输入、固定案例计划、评分状态、逐题对比 |
| `__main__.py` | 与 Web 共用 RunService 的 CLI，以及只读本地知识库诊断、显式测试集导入 |
| `frontend/src/harness/`、`Chat.tsx`、`Harness.tsx` | 统一 run、SSE、运行列表与详情、证据、评测、批次、对比、知识诊断 |
| `tests/`、`frontend/tests/`、`scripts/capture_runtime_evidence.py` | 指向具体一致性风险的回归和可复现 HTTP 证据捕获 |

浏览器断线与任务取消分开。SSE 以持久事件表为唯一来源，支持 `Last-Event-ID` 与 `after_seq`；显式 query 游标优先，同时拒绝跨 run 的 header。终态必须消费至 `terminal_seq` 才关闭。重新生成使用新的 generation，前端替换旧草稿。

查看历史不会调用模型。重跑新建 run 和会话，并保留 parent。恢复同一 run 需要兼容的配置/代码/语料、检查点和尚未推进的会话。总预算从首次领取起算，包含进程中断时间；模型/工具尝试数跨重启保存。

## 3. 实际 HTTP 运行证据

证据由脚本启动实际 `main:app` 子进程并通过本机 HTTP 采集。每次使用独立任务数据库，凭据明确设为空。原始 JSON 保留配置、事件、状态、评测和批次；没有插入成功回答。

| 检查 | 当前配置缺索引 | 上传空库的只读副本 |
|---|---|---|
| run_id | `run_6491119d2d5541b6aa92762a9e908e3e` | `run_47014462d71c4631b19708af049556e5` |
| 请求 | Who is Professor Xiang Liu? | Who is Professor Xiang Liu? |
| 终态 | failed | failed |
| error_code | KNOWLEDGE_SOURCE_UNAVAILABLE | KNOWLEDGE_BASE_EMPTY |
| collection | demo_cleaned | debug_collection |
| 实际记录数 | 不存在 | 0 |
| 模型调用 | 0 | 0 |
| 工具调用 | 0 | 0 |
| 评测分数 | null | null |
| 同一幂等键 | 返回原 run | 返回原 run |
| 历史/SSE补读 | 不新增执行事件 | 不新增执行事件 |
| 重跑 | 新 run、新会话、parent关联 | 新 run、新会话、parent关联 |

两个失败运行均实际记录了连续的五个事件：`run.created → run.started → preflight.started → preflight.failed → run.failed`。最终状态与第 5 个终态事件一致。每份捕获的八项一致性断言均通过。

空库验证使用附带 SQLite 文件的副本；仅用于证明真实预检行为。它不代表完整 railPaper 索引，也不代表已接通用户电脑上的服务。本次操作没有迁移或覆盖原始索引。

源码指纹：`1b450359cfb549bb12df1fd029c0391979803fd7d35a4d23d71cab2aaa69781f`。捕获时记录了基线 commit、dirty 状态、实际源码文件哈希、依赖文件哈希、模型参数及 corpus/manifest 信息。之后只有文档/报告提交发生时，应以源码哈希核对受测实现。

原始证据：[当前配置诊断](evidence/runtime-http.json)、[上传空库副本诊断](evidence/empty-index-http.json)。

## 4. 自动化验证结果

| 验证 | 结果 | 能证明的范围 |
|---|---|---|
| Python 测试 | **79 通过，1 跳过；0失败/0错误** | 原功能回归、运行协议与持久化、预检、实际 Chroma fixture、评测与比较 |
| 前端事件测试 | **7/7 通过** | 去重、顺序、SSE分片/CRLF、generation替换、恢复中的旧终态、完整消费terminal_seq |
| TypeScript + Vite | **通过** | 前端类型与生产构建；不等于浏览器交互通过 |
| `pip check` | **通过** | 本次已安装环境的依赖声明一致性 |
| 实际 Web HTTP 路由 | **7/7 返回200及SPA HTML** | 首页、chat、harness、知识、测试、对比、旧代码实验的服务路由 |
| 正常 live provider + railPaper | **未运行** | 缺实际凭据、目标索引与可信身份 |
| 真正 BGE 权重推理 | **跳过** | 缺 Torch/Transformers 环境及本地权重；未用替代 scorer 冒充 |
| 浏览器点击/布局/多标签重连 | **未运行** | 无可运行 Chromium；官方运行包下载返回403；系统 wrapper 缺二进制 |

[Python JUnit报告](evidence/python-tests.xml)与[前端测试输出](evidence/frontend-tests.txt)包含实际测试条目。Python 的单个 warning 来自 Starlette/AnyIO 弃用提示，不是测试失败。Vite 仍有 Browserslist 数据较旧及 bundle 大小提示，未将此交付描述为前端性能优化。

关键风险已有针对性检查：

- 实际 SIGKILL 一个执行中的子进程，重启领取锁后识别 orphan 为 interrupted，再恢复相同 run；保留第1次中断/第2次完成的工具尝试，最终只存一份会话回答。
- 第二 worker 不会中断仍被第一个 worker 拥有的任务。
- 模型请求可取消；同步读取暂不可取消时保持 cancelling，读取结束后不继续调模型。
- 空库、错 collection、未知 embedding、已确认 embedding 不一致、不同 execution_mode 分别拒绝；查询不创建替代空库。
- 健康库的空检索可正常完成为 insufficient_evidence；不会误记为空库基础设施故障。
- 模型/工具预算跨恢复有效；无穷重复被停止；一次失败流的未记录 token 不会被成功重试覆盖成“完整用量”。
- 评测绑定提交时的不可变 run/events/evidence；之后恢复原任务不改变被评测内容。旧评分器版本不被新代码冒名执行。
- rubric损坏、评分器异常、无评分、运行错误、未运行均保持独立状态；不补0分，不虚构准确率。

## 5. 批次和修改前后比较的实际结果

实际基线：`batch_90c89a730a0540c481625a263be18f26`
实际候选：`batch_b9a706c00e414802957e25a74cbfd9e1`

两批均执行固定的三个诊断请求。它们使用相同条件，作用是验证实际批次和比较系统；没有把其中一批宣称为优化版本。

| 指标 | 基线 | 候选 |
|---|---|---|
| 计划/已执行 | 3/3 | 3/3 |
| 运行失败 | 3 | 3 |
| 有效答案评分 | 0 | 0 |
| 未运行 | 0 | 0 |
| 已评分用例通过率 | null | null |
| 有效配对 | — | 0 |

比较保留三个执行失败案例，四个通过/失败变化格中没有伪造的结果。条件差异为空，所以不能宣称提升。

另外，隔离 fixture 测试实际构造了带冻结来源的确定性 rubric，并验证“通过变未通过”、病例内容变更后的不匹配、评分不可用、未运行保留和覆盖率。这些验证了比较算法；它们不是真实模型的质量对照实验。

## 6. 规格验收矩阵

| 规格场景 | 状态与证据层级 |
|---|---|
| chat与harness共享run | API记录与前端接线已验证；浏览器点击待验 |
| 重复幂等提交 | 实际HTTP通过；参数冲突隔离测试通过 |
| 多步知识任务 | 注入provider的真实执行循环通过；live provider任务未验 |
| 知识库为0 | 附带真实空库副本HTTP通过，模型调用0 |
| collection错误 | 隔离数据库测试通过，不自动创建 |
| embedding未知/不兼容 | 隔离索引测试通过，区别错误码 |
| 检索片段/排名/实际上下文 | 真Chroma合成数据及注入重排测试通过；目标语料未验 |
| 健康库资料不足 | fixture通过，completed/insufficient_evidence |
| 瞬时工具故障 | fixture重试通过，保存attempt和失败观察 |
| 用户取消 | API/执行器测试通过，浏览器按钮待验 |
| SSE断线补读 | 实际HTTP补读及前端状态测试通过，浏览器断网待验 |
| 历史查看不执行 | 实际HTTP事件不增加；fixture调用计数不增加 |
| 重新运行 | 实际HTTP新run、新会话、parent关联通过 |
| 进程重启/恢复 | 实际SIGKILL fixture通过，恢复条件与预算受限 |
| 会话/权限隔离 | 数据库owner测试及本机Origin/Host/输入边界通过；无远程用户系统 |
| 未评测分数 | 默认null，API与fixture检查通过 |
| 评分器故障 | 明确error、分数null，原run不被改成失败 |
| 固定测试批次 | 不可变计划、未运行null、真实诊断批次通过 |
| 修改前后对比 | 真实诊断报告+fixture转移矩阵通过；实际质量提升未验 |
| 旧聊天协议 | 同RunService的JSON和换行流测试通过，不双跑 |

## 7. 明确的未完成项与运行边界

1. **真实资料接入**：需要有权访问的完整 railPaper 存储/逻辑导出或原文，以及可信 embedding provider/model/revision/dimension/前处理记录。未知来源时必须独立重建。不能把118次姓名提及预设为已支持的事实或验收数。
2. **实际模型与检索验收**：需要聊天和embedding端点、凭据、权限与网络。应先只跑检索探针，再检查重排与送入上下文的证据，最后验证人物回答和引用。此交付没有成功问答证据，也没有真实模型准确率。
3. **固定事实测试集**：需要从真实语料独立标注约20个有来源的用例并冻结。当前只有3条无准确率标签的诊断请求；真正的railPaper acceptance套件明确unavailable。
4. **BGE与浏览器**：真实本地BGE推理、浏览器实际点击、窄屏布局、浏览器断网和多标签流程仍需有运行条件时验收，见[使用指南](harness_user_guide.md)。
5. **历史文件迁移**：旧 `session_memory/*.json` 原件保留，新会话写入SQLite；旧字典字符串历史没有自动转换。它们不会被冒充为新的真实run。
6. **部署边界**：V1是本机单用户、单执行器、只读任务工具。POSIX锁不覆盖原生Windows，多worker租约/跨主机队列/远程账号接入均不在已验证范围。
7. **恢复边界**：有检查点且版本兼容才恢复；会话推进、代码/数据改变、预算耗尽或已请求取消时拒绝恢复。无法重现旧环境时只允许新记录重跑，不声称部署了旧代码。
8. **UI边界**：当前会话恢复最近100条，完整历史在工作台分页；批次选择器最近50个，无批次分页控件；没有历史运行环境部署器、拖拽流程编辑器或LLM辅助grader。

## 8. 启动和演示顺序

按照[README](../README.md)启动。当前工作区的运行证据并不表示用户电脑上的 `127.0.0.1:4001` 已更新；需要拉取交付分支、安装对应依赖、构建前端和重启服务。

1. 打开 `/harness/knowledge` 查看实际有效配置与错误。没有资料时保留真实阻塞。
2. `/chat` 提问，打开相同run的完整记录，查看错误或真实工具/证据链。
3. 刷新历史详情；通过已存事件和证据重看过程，不再调模型。
4. 运行单次检查；理解机械检查与事实正确性的区别。
5. 修复数据或代码后从新会话重跑，再运行固定批次。
6. 对比两批，先看版本/语料/模型差异，再看有效配对和未完成项。

不要将本报告的失败诊断或合成fixture包装成真实资料问答完成。完整JSON、测试条目和具体缺项共同构成交付证据。
