# 从资源清单到可分析样本

核对字典版本、实际授权、测量时点、合并键、撤回和失访记录。区分可申请的数据与已经拿到的数据。

按分析终点或分层标签 endpoint 分行。pool 是同一目标人群总人数，a 和 b 分别是有两种测量的人数，均包括两者兼有的人。both 为共同人数，eligible 为其中符合该终点条件的人数，events 为其中至少一次达到终点的人数。按人去重，未知值留空。

在同一人群、同一观察口径下，共同人数在 max(0, a + b − pool) 与 min(a, b) 之间。还需满足 events ≤ eligible ≤ both。仅知道两项测量总数时无法推出事件数。多次事件、不同访视和按行计数需另定口径。

在含 inputs 和 outputs 的工作目录运行 scripts/check_counts.py。inputs 中应只有一份表头符合 assets/coverage.csv 的 UTF-8 CSV。检查 outputs/counts-check.json 的原行、缺值和冲突，再独立判断定义、授权与精度是否足够。
