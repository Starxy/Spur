# 从资源目录到可分析的共同样本

优先读取当前版本字典、原始分布和批准范围。目录条目只能论证可申请的内容。用版本和时间对齐资料，核查合并键、变更记录、删失、撤回和缺失人群是否系统不同。例如 UK Biobank 的运行环境可查[平台说明](https://www.ukbiobank.ac.uk/use-our-data/research-analysis-platform/)，具体可用范围依项目实际批准与文件而定。

## 核对汇总数

约定每行的 endpoint 是唯一的分析终点或分层标签，pool 是同一目标人群总数。a、b 表示有两种测量之一的人数，各自都包含两者兼有的人。both 是共同人数，eligible 是共同测量且符合该终点分析条件的人数，events 是这些人中至少一次达到该终点的人数。均按人去重。空白表示未知。

在相同人群与观察口径下，交集至少是 max(0, a + b − pool)，至多是 min(a, b)。再核对 events ≤ eligible ≤ both。只有两种测量各自的总数，无法推断事件数。多次事件、不同访视、不同底数或按行计数不能套用这张表。

已获 run_python 权限且确认适用时，先读脚本，以 skill_id 指定本版，name 传 scripts/check_counts.py。程序从 inputs 选择唯一一张表头与示例完全相同的 UTF-8 CSV，核对格式、界限和缺值，在 outputs/counts-check.json 保留来源摘要、原行和问题。存在多张符合的表时先明确版本。没有脚本授权也可按上述公式手算。脚本无法判断定义、审批或统计效能。
