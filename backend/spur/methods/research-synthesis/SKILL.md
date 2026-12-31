---
name: research-synthesis
description: "需要做文献检索、领域综述、研究空白判断、引文核查或综合冲突证据时使用。"
metadata:
  display-name: "文献调研与证据综合"
---

# 文献调研与证据综合

先把待判断的说法拆成研究对象、方法或干预、对照、结局和适用条件。若只核查一句引文，直接追到原文和上下文即可。

1. 列出纳入与排除条件。用主题词、同义词、方法旧名各做一轮检索，记录检索库、实际检索式和日期。沿关键论文查参考文献及后续引用，另搜相反结论、勘误与撤稿。限定来源时在限定范围内完成。
2. 分清出版版本与独立研究。预印本、期刊版和二次分析可能共用同一批数据。核对人群、采样时间和数据来源，记录重叠；关键信息冲突时保留版本差异。
3. 每条主张回到支撑它的图表、原句和方法。核对分母、比较基线、效应方向、区间与限制条件。只有摘要时标明核查层级。给出可定位的出处，未读到的部分留空。
4. 按证据直接性、研究质量和适用范围解释分歧。比较口径不同的结果分列。提出研究空白时说明最接近的先例做到了哪一步，以及什么新证据能改变当前判断。

## 配套文件

- 制定筛选口径时用 [筛选指南](references/screening.md) 和 [证据地图](assets/evidence-map.md)。
- 批量题录按 [版本核查](references/versions.md) 运行 [DOI 核对脚本](scripts/doi_audit.py)，用 [证据表](assets/evidence.md) 记录来源。
- 核对单条论断可参照 [原文判断](references/entailment.md)、[最低证据要求](references/minimal.md) 和 [判断表](assets/judgment.md)。
- 对有限摘录做覆盖复核时，先读 [回查规则](references/readback.md) 与 [计分约定](references/scoring.md)，再按数据格式使用 [核对程序](scripts/audit.py) 和 [判断记录](assets/decision.md)。
