---
name: summarize-table
description: "从 CSV、TSV 明细按部门、类别或日期汇总数值，核验合计、分母和异常行。适合费用、用量、订单或工作量。"
metadata:
  display-name: "表格分组与核算"
---

# 表格分组与核算

用 inspect_tables 或 read_material 确认一行代表什么，列名、单位、筛选范围和总计行是否已混入明细。先决定汇总口径，避免平均数再平均或混合币种。

1. 根据 [口径与示例](references/semantics.md) 选 group 和 value。按 [示例配置](assets/summary.json) 写 outputs/summary.json，或提供一份同名输入。不要更改原件。
2. 有权限时用 run_python 传技能 id 和 [scripts/summarize.py](scripts/summarize.py)。外部可从工作目录运行 python path/to/summarize.py。结果在 outputs/summary-result.json，保留源表摘要、逐组行数、异常行和未分组行。
3. 按 [复核清单](references/reconcile.md) 复算至少一个小组，列清不参与项目、样本量和可能改变结论的缺项。用户要表格时给可复用结果，并说明取整口径。
