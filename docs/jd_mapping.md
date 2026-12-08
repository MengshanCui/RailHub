# 项目与实习职责对应

状态基于本仓库的代码和实际运行。Mock 可展示接口和工程流程，真实模型能力需要单独实验验证。

| 岗位要求 | 状态 | 可以展示的证据 |
|---|---|---|
| Agent Harness | 已实现 | agent_harness/agent.py 的 Agent.run 和工具观察循环。三个任务都跑过 |
| Tool Calling | 已实现 | agent_harness/tools.py 的 Registry.invoke 校验参数并调用实现。tests/test_provider.py 用官方 SDK 和 Mock HTTP 验证 tool_calls 解析 |
| Agent Runtime | 已实现 | Agent._ask、_execute_calls、Workspace.digest、Journal.load_checkpoint。测试覆盖预算、超时、重试以及恢复时只写一次 |
| Sandbox | 部分实现 | benchmark/verifier.py 的 DockerVerifier.evaluate 构造隔离执行，测试覆盖进程通信和时限。当前 Docker daemon 访问受限 |
| Rollout | 部分实现 | benchmark/rollout.py 的 reset、step 和 reward 接口。测试覆盖完成、失败、回归降分。尚未接入策略采样和训练 |
| Trajectory Synthesis | 已实现 | 每个 run 写 model_reply、tool_started、tool_result 和独立验收。实验实际产出 12 条 Mock 轨迹 |
| Data Pipeline | 已实现 | data_pipeline/pipeline.py 的 validate、classification、build_dataset。去重后保留 6 条轨迹，并保留排除原因 |
| Benchmark | 已实现 | benchmark/tasks 的三个小任务来自真实代码，包括分块、嵌入批处理与重排 |
| Rubric / Verifier | 已实现 | benchmark/checks.py 为输出及调用次数设定预期，并区分可见、隐藏和回归用例。Docker 下的实际运行仍待验证 |
| Failure Onset | 已实现 | benchmark/evaluator.py 的 diagnose 输出最早可观察错误、步骤、工具和可追踪事件。Mock 对照的共同起点是第 3 步缺参数 |
| SFT/DPO Data Construction | 已实现 | build_dataset 导出可追溯的 3 条 Mock SFT 和 3 对 Mock DPO。默认训练导出为空 |
| Context Engineering | 部分实现 | 基于工具的按需读取、行范围、搜索上限、有限上下文和预算。未做摘要器及多模型上下文消融 |
| Experiment Management | 已实现 | benchmark/runner.py 支持固定配置、重复、批次并发、失败重跑及机器可读结果 |
| 实际模型后训练 | 尚未实现 | 当前只有候选数据构造与 reward、环境接口验证 |
