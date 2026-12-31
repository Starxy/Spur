---
name: analysis-reproduction
description: "用于样本对齐、数据质量审计、统计分析、结果复算、对照实验和复现差异排查。"
metadata:
  display-name: "数据分析与实验复现"
---

# 数据分析与实验复现

先确定需要解释或重现的数值、图表、版本与误差容限。保留原始数据，把派生表、脚本和运行日志分开保存。

1. 核查字段定义、计量单位、缺失标记与样本键。逐步记录输入行数、唯一对象数、排除原因和最终分母。对重复键、未配对的访视、无效值各查一个原始例子。
2. 针对研究问题选择估计量，明确独立单位、重复测量和分组结构。先复算一个可手算的例子，检查符号、量纲和极端输入，再跑完整分析。报告效应大小与区间，说明假设和缺失处理对结论的影响。
3. 复现时记录数据和代码版本、环境、参数、种子、命令及退出状态。先复跑基线，再在相同数据划分和资源条件下比较候选方案。按运行逐一配对，保留失败记录。
4. 比对目标与实际值，标出从哪一步开始不一致。依次固定输入、预处理、算法与汇总口径排查，说明差异是否改变研究结论。交付复跑步骤和可核对的产物。

## 配套文件

需要程序时先读对应输入约定和脚本，在含 inputs 和 outputs 的工作目录运行。仅复制所需数据到 inputs，配置与结果放在 outputs。示例中的值要换成实际口径。

- 多表配对用 [配对说明](references/pairing.md)、[配置样例](assets/pairing.json) 和 [配对审计](scripts/pair_audit.py)。
- 分组汇总用 [字段含义](references/semantics.md)、[总数复核](references/reconcile.md)、[配置样例](assets/summary.json) 与 [汇总程序](scripts/summarize.py)。
- 核查换算时可查 [单位规则](references/units.md) 和 [边界检查](references/limits.md)。用 [配置样例](assets/quantity.json) 与 [换算程序](scripts/check.py) 验算支持的公式。
- 按 [运行记录](assets/run-record.md) 记录实验，用 [成对比较](references/paired-runs.md)、[比较配置](assets/comparison.json) 和 [复算程序](scripts/paired_runs.py) 查明差异。
