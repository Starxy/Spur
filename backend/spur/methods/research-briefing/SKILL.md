---
name: research-briefing
description: "准备科研组会、项目进展汇报、阶段决策材料或多人研究总结时使用。适合将多份研究结果与不同意见整理成有依据的建议。"
metadata:
  display-name: "科研汇报"
---

# 科研汇报

先确定听众要判断的问题和可用时间。开头给出当前判断、最有力的依据以及需要听众决定的事项。按这次汇报的范围选择内容。

1. 找到上次决定与验收条件，列明本次新增的数据、实验或反馈。以相同口径比较前后变化。分母或方法有调整时，把调整的影响与实际进展分开。
2. 每项关键判断对应一张图、一个数或一段可定位的原文。图表注明样本范围、单位、对照与不确定性，保留会改变结论的异常结果和失败试验。
3. 对存在分歧的判断，分别呈现双方依据、共同前提和最小判别实验。说明继续投入、缩小范围和暂停各自的代价，给出建议和触发改判的条件。
4. 收尾列出下一步、依赖条件、预期产物和复查节点。负责人和日期仅采用已确认的信息。交付前回读关键内容，核对附件与正文引用。

## 配套文件

- 用 [决策记录](references/decision-ledger.md) 和 [组会模板](assets/meeting.md) 梳理会议材料。
- 规划后续工作时查 [工作日](references/calendar.md) 与 [依赖冲突](references/conflicts.md)，按 [计划样例](assets/plan.json) 使用 [工期计算](scripts/schedule.py)。
- 需要可编辑文件时按 [报告内容](references/report.md) 或 [单元格类型](references/cells.md) 准备 [文稿配置](assets/report.json) 或 [工作簿配置](assets/book.json)，在含 inputs 和 outputs 的工作目录执行 [文档生成脚本](scripts/build.py) 并保留同目录的 [组件](scripts/parts.py)。用 --config 指定实际配置文件名。
- 有明确交付清单时可查 [检查规则](references/checks.md) 和 [交接说明](references/handoff.md)，按 [配置示例](assets/checks.json) 使用 [核查脚本](scripts/check.py)。
