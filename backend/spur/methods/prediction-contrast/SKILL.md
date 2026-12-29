---
name: prediction-contrast
description: "多种假设都能解释现有结果时，对照逐条件预测和测量分辨率。在给定开销内选择可区分最多假设对的观测，保留同分方案和不能判断的部分。"
metadata:
  display-name: "竞争假设与观测选择"
---

# 竞争假设与观测选择

先明确研究者准备做的选择。给每个解释一个固定编号和版本，列出预测相同的部分，找能让预测分开的条件。相近机制不要靠改名字重复计票。

1. 对照 [判别原则](references/criteria.md) 列出每个条件下的读数范围、单位、分辨率和额外成本。标明范围来自已有记录、理论推导还是待确认的假定。只有定性依据时，给出各自的方向和反例，勿编造范围。
2. 有数值和预算时按 [数据说明](references/format.md) 准备 [预测表](assets/predictions.csv)，在工作区另存 outputs/predictions.csv，或只提供一份同名输入。核对 [scripts/contrast.py](scripts/contrast.py)。run_python 传本技能 id、脚本路径和 argv，例如 ["--budget","3"]。也可在工作区根目录运行 python path/to/contrast.py --budget 3。
3. 从 outputs/observations.json 回查每个条件能区分的假设对、留下的盲区和并列方案。建议下一步时，说明哪些观测结果会改变选择，若读数与所有解释都不符，回查测量再修订假设。对不同预算或分辨率的重算注明变化。

这份建议只比较观测的判别能力，不能据此确认解释成立或自行开展实验。正式投入前把关键假设、风险与取舍交给研究者。
