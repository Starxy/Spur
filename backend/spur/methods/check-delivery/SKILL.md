---
name: check-delivery
description: "在交回文稿、表格、清单或多份文件前核对文件名、字数、必须包含和禁止出现的内容。适合格式受限的答复和需要逐项验收的任务。"
metadata:
  display-name: "交付前检查"
---

# 交付前检查

先将原要求拆成内容、数量、格式与去向。仅把确实来自用户或已有约定的硬性要求写入清单，不擅自扩充验收。没有文件时直接逐项核对最终答复，若要求只返回正文则不附加自检记录。

有文件时按 [规则说明](references/checks.md) 填写 [清单](assets/checks.json)，保存到 outputs/checks.json。使用 run_python 和当前技能 id 运行 [scripts/check.py](scripts/check.py)，或从工作区根目录执行 python path/to/check.py。检查后用 read_output 回看目标行，修正再核对最终版本。缺项时先说明实际能交什么。

文件、字面要求、事实与最终投递分开核对。根据 [交付核实](references/handoff.md) 检查依据与人名、数字，不把运行自检等同于人工签收。
