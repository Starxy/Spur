---
name: research-design
description: "用于提出可证伪的研究问题、比较竞争假设、评估数据可得性、规划对照与独立验证，或在资源有限时选择下一项实验。"
metadata:
  display-name: "研究设计"
---

# 研究设计

从研究者下一步需要作出的决定出发。说明目标人群、分析单位、比较对象和主要估计量，把可回答的范围写成一句话。

1. 找出至少一个能解释相同现象的替代假设。对每种解释分别写下预期观察、可排除它的结果、仪器分辨率和潜在混杂。优先安排能区分解释的最小对照。
2. 核对实际可用的数据版本、授权、测量时点、脱落和缺失。区分名义总数、共同测量数、符合条件数与有效事件数。对缺少的数量给出可推出的上下界，列出会改变可行性判断的缺口。
3. 预设主要指标、实质差异阈值、误差来源和不确定性估计方式。说明随机化或匹配、盲法、重复测量、划分和防止信息泄漏的办法。样本量依据应与分析单位和精度目标相符。
4. 写清试点的成功、暂停与停止条件。把事先约定的比较与探索性分析分开，记录更改理由。输出能指导下一次采集或评估的具体方案。

## 配套文件

- 对照与协议可参考 [判别性检验](references/discriminating-test.md)、[设计草案](assets/design-note.md)、[验证检查](references/validation.md) 和 [协议模板](assets/protocol.md)。
- 按 [资源表](assets/inventory.md) 和 [人数定义](references/access.md) 核对数据。汇总表符合 [示例](assets/coverage.csv) 时可用 [人数检查](scripts/check_counts.py)。
- 观测选择可按 [判别标准](references/criteria.md) 和 [输入约定](references/format.md) 整理 [预测表](assets/predictions.csv)，使用 [条件比较](scripts/contrast.py) 查找盲区。
- 资源取舍可参照 [硬约束](references/constraints.md) 与 [敏感性分析](references/sensitivity.md)，将 [候选条件](assets/options.json) 交给 [筛选程序](scripts/frontier.py)。
