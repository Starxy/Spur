---
name: decision-matrix
description: "根据预算、工期、容量等硬条件筛选候选项，再比较多个目标。适合采购、选型、安排或需要说明权衡的日常决策。"
metadata:
  display-name: "多方案比较与取舍"
---

# 多方案比较与取舍

确认哪些是不可违反的条件、哪些只是偏好。先对齐同一单位、税费范围和时间窗口。看到不全的价格或配置时保留未知。

- 依照 [约束示例](references/constraints.md) 拆解条件。用户没有给权重时先给满足条件的非劣选项，说明需要取舍的两点，不替用户发明比例。
- 有可比数据时按 [候选表示例](assets/options.json) 写 outputs/options.json，也可用对应输入。通过 run_python 传技能 id 和 [scripts/frontier.py](scripts/frontier.py)，外部执行 python path/to/frontier.py。用原始指标核对结果。
- 按 [敏感性检查](references/sensitivity.md) 说明建议会在什么条件下改变。输出用户需要的决定和关键依据，不把一张表当成已经执行了采购或预订。
