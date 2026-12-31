# 按划分和种子比较实验

先核实代码与输入版本、训练集和评价集的划分、随机过程、预处理和指标方向。相同种子不保证不同实现使用同一随机过程。误差越低越好时，基线 0.5、候选 0.3 的改善是 0.2。若准确率越高越好，相同数字对应的改善为 −0.2。

准备含 split、seed、method、score 四列的 CSV。每个划分和种子在每种方法下只允许一条记录。把 assets/comparison.json 按实际文件名、方法和指标方向 higher 或 lower 改写到 outputs/comparison.json。从工作目录运行 scripts/paired_runs.py，检查 outputs/paired-runs.json。

查清无法配对的运行，按划分分别报告改善幅度、方向和离散程度。重复种子共享同一评价集时，给出种子间波动与新样本不确定性的区别。
