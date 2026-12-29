---
name: quantity-check
description: "定量推导、测量换算或复核他人的计算时，核实变量定义、符号、量纲、数量级和边界，区分公式假设与计算错误。"
metadata:
  display-name: "量纲与数量级复核"
---

# 量纲与数量级复核

先写清所求量对应的对象、参考系、方向、时间和单位。逐项标出原件给定量、定义、需要的假设和独立校验量。求大小与求带符号的分量会得到不同答案。图、定义或条件缺失且影响结果时，指出缺口，别反推缺失数据。

1. 用符号列出关系，再代数值。按 [定义与量纲](references/units.md) 检查相加项、指数和分母。到最后一步才按题意换算或舍入。
2. 乘除、整数幂和同量纲相加可用 [核算示例](assets/quantity.json) 另写 outputs/quantity.json。核对 [scripts/check.py](scripts/check.py)，用 run_python 传当前技能 id 和脚本路径，或在工作区运行 python path/to/check.py。脚本返回各项和目标单位下的总量，在 outputs/quantity-result.json 保留配置摘要。简单换算可直接复核。超出脚本范围的公式另算。
3. 按 [独立验算](references/limits.md) 做一次能发现建模错误的交叉检查。单位对了仍可能选错边界条件。遇到矛盾先回查定义、正负与近似，再报告判断。

按用户约定交回。用户只要一个数时只给该数。写研究记录时才列出公式、来源、边界与尚未验证的假设。
