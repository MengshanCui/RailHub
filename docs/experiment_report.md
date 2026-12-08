# 首轮 Harness 对照实验

在三个 Rail 函数快照上分别运行两次。两组用同一个 scripted Mock、同样的初始代码、工具校验、验收测试和预算。唯一改变的是参数错误发生后，模型收到一条笼统失败消息，还是能看到缺失的具体字段。两组都故意在第 3 步少传 new，来测恢复机制。

| 指标 | 笼统反馈 | 具体反馈 |
|---|---:|---:|
| 独立验收通过 | 0/6 | 6/6 |
| 独立测试通过率 | 56.25% | 100% |
| 工具调用成功率 | 75% | 83.33% |
| 无效工具调用次数 | 6 | 6 |
| 有工具错误且恢复并通过验收 | 0/6 | 6/6 |
| 平均模型步数 | 4 | 6 |
| 超时率 | 0% | 0% |
| 回归失败率 | 0% | 0% |

两组最早的错误都是第 3 步 edit_file 参数不完整。笼统反馈组提交未修改的快照，新增验收不能通过。具体反馈组下一步补上缺失字段，再执行可见测试和独立验收。恢复花了额外两步，符合实验设置。

这组结果验证了反馈和恢复逻辑。Mock 只执行预先设计的决策，因此重复两次用于验证系统可重复，不能估计真实模型的能力或置信区间。API 用量和成本字段为空。运行耗时保存在本机的实验报告中，受设备和并发影响。 [汇总 JSON](../experiments/results/mock_summary.json)

12 条原始轨迹含 6 条独立 Mock 通过和 6 条有效失败。相同重复轨迹去重后保留 6 条。开启 Mock 演示开关后，可导出 3 条 SFT 和 3 对 DPO。默认训练导出没有样本，因为本轮没有真实 provider 轨迹。原始 JSONL 仍可按任务和错误归因查询。

SFT 候选采用含 messages 和 tools 的 Chat Completions 结构。触发工具错误的 assistant 回合保留为上下文，标记 weight 为 0。DPO 候选也保留完整的多轮轨迹。导入目标训练器前，可通过 provenance 和验收证据复核样本。 [多轮 SFT 消息权重说明](https://developers.openai.com/api/docs/guides/fine-tuning-best-practices#multi-turn-chat-in-training-data)

## 任务与验收

| 任务 | 快照源 | 新用例与回归用例 | 原始通过数 | Mock 候选通过数 |
|---|---|---|---:|---:|
| chunk-budget | tools/pdfSplitTest_Ch.py 的 sent_tokenize 与 split_text | 空格、重叠、长句、空输入 | 3/5 | 5/5 |
| embedding-batch | vectorSaveTest.py 的 generate_vectors | 去重、每批大小、短响应、空输入 | 3/6 | 6/6 |
| rerank-duplicate | mainReranker.py 的 format_docs | 去重、最高分文档、并列稳定、空输入 | 3/5 | 5/5 |

批处理优化直接记录替身 API 的调用批次和输入个数，同时要求逐位置输出完全一致。这个实验没有改检索索引或排序模型参数，因此不报告 Recall@K 或 MRR 效果。

## 复现

在仓库根目录执行，输出目录使用未创建的路径。

~~~sh
python3 -m agent_harness batch --config experiments/configs/mock.json \
  --output experiments/local/reproduce-mock
python3 -m agent_harness dataset experiments/local/reproduce-mock/runs \
  --output experiments/local/reproduce-demo --include-mock
python3 -m agent_harness inspect experiments/local/reproduce-mock/runs \
  --reason invalid_tool_arguments
~~~

真实 Docker 运行、真实模型能力对照和模型后训练在本轮均无结果。当前 Docker daemon socket 访问受限，真实 API 需模型、预算和授权。
