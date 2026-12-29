---
name: experiment-replay
description: "准备做获准的小样例、核查已有程序或复现实验图表时使用。"
metadata:
  display-name: "小规模实验与复现"
---

# 小规模实验与复现

准备做获准的小样例、核查已有程序或复现实验图表时使用。

先分清用户要求的是解释现有结果、提出计划，还是实际运行。没有运行许可时只给可复核的方案。对真实运行，确认脚本、输入版本、依赖、资源上限和预期产物。记录最简单的参考方法以及对照共用的条件。

## 执行与核查

- 查看输入示例和异常情况。先用可手算的小样例校验指标，再用授权数据。原件只读。需要保存程序时用 write_output，运行用 run_python，同一次重试复用 request_id。
- 保存命令或工具名、随机种子、输入和脚本版本、结束状态、标准错误与关键输出。失败也有价值，说明失败发生在哪里以及是否已有部分结果。回执不明先核实，不重复提交。
- 复核同伴的交回件时先读全指定版本。获准后用 replay_python 复跑原程序，比较缺失、额外和不同的输出。字节相同仍要核对计算含义。需要换数据、扩大算力或另装依赖时请示。
- 若结果来自不同批次或计算口径，保留分别可用的事实。未经核对的结果不能据此排优先级。

## 交回

注明哪些动作实际做过，哪些仅提出建议。交回程序与必要结果，列出复现方法、差异和未验证部分。用 record_finding 绑定 experiment_id 可保留未奏效的路线和原始报错来源。

## 配套文件

按数据划分和随机种子比较多次运行，检查改善的方向和幅度。

先按需阅读 references 的核查步骤，结合原件核实。交回时按需使用模板，删掉未用的占位符。

- [assets/comparison.json](assets/comparison.json)
- [assets/run-record.md](assets/run-record.md)
- [references/paired-runs.md](references/paired-runs.md)
- [scripts/paired_runs.py](scripts/paired_runs.py)
