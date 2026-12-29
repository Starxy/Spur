---
name: evidence-budget
description: "比较两种固定阅读预算的选句或检索方案时使用。分开核算局部断言、独立验证以及更换方案后新增和丢失的证据。"
metadata:
  display-name: "论文出处与选句复核"
---

# 论文出处与选句复核

先读组会约定，确认每篇允许的句数、判据由谁制定、什么条件下可以停止回查。独立复测只在原文提供复测时才有可判断的分母。片段里出现目标词，不等于它支持整条主张。

1. 对齐标注和两套选句。表头、联合条件、分母与缺项规则见 [判定规则](references/scoring.md)。句号编号只在同篇内有意义。
2. 有 Python 权限时，用 [逐篇复算](scripts/audit.py) 生成 outputs/evidence-audit.json。Spur 的 run_python 传该技能 id 和 scripts/audit.py，无需复制脚本。在其他环境把三份 CSV 放入 inputs，运行 python scripts/audit.py。读取标准输出和逐篇结果。没有运行权限时按判据逐篇核对，注明实际范围。
3. 依照 [回查示例](references/readback.md) 返回原文检查新增、退步和共同失败。找一条能推翻所提建议的证据，保留被否定的读法和位置。明确哪些判断来自人工标注，哪些确实重读了原文。
4. 交回时可用 [组会结论](assets/decision.md)，列出两种预算下的配对变化、可核实范围和例外。将是否扩大验证交给研究者。
