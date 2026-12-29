---
name: work-schedule
description: "收到截止日、交付清单、并行工作或临时延期时，将需求整理成带依赖、最早交期和冲突的执行计划。"
metadata:
  display-name: "任务拆解与排期"
---

# 任务拆解与排期

先锁定终点、必须交付的版本和谁能确认完成。把目标拆成有可检查产物的任务，只连真正必须先完成的前置条件。没有日期要求时按先后顺序给出行动即可。

- 有明确工期时，按 [计算口径](references/calendar.md) 填写 [计划样例](assets/plan.json)。用 write_output 将计划放到 outputs/plan.json，或授权 inputs 中同名文件。可通过 run_python 执行 [排期脚本](scripts/schedule.py)，传该技能 id 和脚本相对路径。外部可从有 inputs 的目录运行 python path/to/schedule.py。
- 对照 [冲突检查](references/conflicts.md) 判断能否并行。提供最早交付日、关键依赖和最可能影响它的假设。人员没有空、预算或审批未确认时，说明影响，保留原方案和可选调整。
- 涉及日历和通知时区分计划、草稿和实际发生的操作。仅在用户要求并有相应权限时写入日历或发送。
