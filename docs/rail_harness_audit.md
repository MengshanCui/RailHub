# Rail RAG 源码审计

本轮审计以合并网站后的 GitHub 提交 7921edc9a013e0b3000c07892b24d402c8e4221f 为基准。本地 checkout 的源代码树与该提交一致。Rail 适合做小型 Coding Agent benchmark。切块、嵌入批处理和重排可以各自抽取并用合成数据验收，整套网站和知识库无需进入任务工作区。

| 代码位置 | 实际职责 | 离线验证 |
|---|---|---|
| frontend/src 与 frontend/vite.config.ts | RailHub 的网站和聊天页面，开发时代理 FastAPI 的聊天请求 | TypeScript/Vite 构建后可检查路由和静态资源 |
| vectorSaveTest.py、tools/pdfSplitTest_Ch.py、tools/pdfSplitTest_En.py | CSV、PDF、TXT 读取和分段，对接 Embedding API 将向量和元数据写入 Chroma | 合成段落、CSV 以及替身 Embedding Provider |
| main.py | FastAPI 入口，Chroma MMR 检索、prompt、OpenAI 兼容生成、JSON 或分块回复及文件会话历史 | 临时 Chroma 索引和本地模型缓存，使用 HTTP MockTransport 替代付费 API |
| mainReranker.py | BGE Cross-Encoder 根据 query 和候选文档重新打分，拼接前两条文本 | 小型替身模型核对排序、去重和调用次数，也能用已缓存的 BGE 检查完整链路 |
| mainMemory.py、rag_fastapi_debug.py、test.py | 历史实验入口，各有模型、会话或流式处理变体 | 逐项隔离后可测。文件名带 Test 的原有客户端主要是手工服务调用 |
| runtime files | Chroma 索引、会话记录、文档和编译缓存 | Benchmark 只取审计过的函数快照和合成输入 |

主服务依赖 FastAPI、LangChain、ChromaDB、OpenAI 兼容 HTTP 接口和 PyTorch/Transformers。Reranker 模块导入时加载 BGE，首次运行需要模型文件能访问，离线可以用本地缓存。处理文档的分支另用 pandas、PyPDF2、pdfminer 和 NLTK。现有 requirements.txt 的固定版本覆盖主链路的主要依赖，文档处理和旧实验的附加依赖还需按各入口核对。

审计中定位了三个实际可重现的行为问题。原切块代码未把拼入的空格计入预算。嵌入批处理会送出重复字符串。重排阶段直接取前两个候选，同文档文本可能占两个席位。每个任务有 Git 基线、函数快照 SHA-256、固定工作文件和独立验收。独立测试同时覆盖已有空输入行为及输出顺序。

已观察到三个 Python 源文件和四个已跟踪字节码文件含疑似 OpenAI 风格凭据，扫描只记录匹配类型和文件位置。有效性未验证，命中的值未读取到报告、发送或用来请求 API。仓库还跟踪了 PDF、SQLite/Chroma 数据、历史 session 和字节码，数据发布权未核实。直接将完整仓库打包给外部模型或公开会包含超出任务所需的内容。当前实现只发送经过审核的三个代码快照和合成测试观察。旧敏感文件及其历史仍属于原项目。

当前环境有 Docker CLI，访问 Docker daemon socket 被工作环境拒绝。Docker 工具构造和超时处理有测试，实际容器运行还需要可访问的本地 Docker。原业务回归已使用真实 Chroma、缓存 BGE 和 Mock HTTP 服务运行。
