# 让科研结果改变下一步

这是可以在终端运行的本地参考实现。先看一项合成比较，换掉一份输入，再看系统为什么派出了不同的任务。Windows、macOS 或 Linux 可用，建议 Python 3.11 以上。只用 Python 标准库，无须安装依赖。下列命令在解压后的 research-planner 目录执行。在 Windows 上也可以将 python 换成 py -3。

**适用边界**　程序读取人工整理的文献摘要标注和虚构的配对误差表。它真的做计算、候选选择、拒绝、复算和记录。研究者、反方、复核者、导师均由规则或模拟操作扮演。没有实际登录模型、联网检索、训练模型、运行临床分析或提交外部作业。不要输入真实受限材料。SQLite 示例不提供生产隔离、认证或恶意篡改防护。所有决定都是模拟记录。

## 在五分钟内核对主线和两条分歧

```text
python -X utf8 run.py
python -X utf8 run.py --case stable
python -X utf8 run.py --case loss
python -X utf8 run.py --case conflict
python -X utf8 run.py --list
python -X utf8 -m unittest discover -v
```

| 输入 | 应看到的研究进度 | 为什么走到这一步 |
|---|---|---|
| main --critic | 8 轮，总体和组内均能对上 | 额外的反方角色构造反例，提出原计划里没有的 Q1。 |
| offset --critic | 8 轮，总体能对上，组内存在抵消 | 相同的提案和总体结果，分组核查使后续建议改变。 |
| main | 7 轮，建议暂缓扩大，剩 1 单位 | X 批加权总体达标，分来源出现相反方向。Y 批复核未达门槛。构成重算能重现结果。 |
| stable | 6 轮，可提请独立验证，剩 2 单位 | 两批均达标，等条件对照也达标。不能直接解释机制。 |
| loss | 3 轮，建议暂缓扩大，剩 8 单位 | 只超过弱参照，未超过预定的简单基线。没有派发结构和外批检查。 |
| conflict | 8 轮，建议暂缓扩大，剩 0 单位 | 权重解释不足。系统为未预先派发的下降分布问题生成 4 项补查提案，并选出一项。 |
| no_control | 6 个有效轮次，另有一次缺件 | 缺失结构对照不阻断整体预测复核。不利结果优先报告，另列缺项。 |
| keyless、overlap | 1 轮，等待 | 对象标识缺失或重叠。尝试检查不算完成研究。 |

在 `examples/main.json` 的副本中改动 `local` 或 `outside` 下的合成数值，保留其他信息，改用 `--input` 重跑。策略不读取案例名。输入数字是无量纲的演示误差，不是生物测量。调试时不要把改过的输入写回原库，使用新文件保存新版本。

```text
python -X utf8 run.py --input examples/main.json --save my-report.json
python -X utf8 run.py --input examples/stable.json --json
```

## 让反方质疑系统自己的解释

```text
python -X utf8 run.py --case main --critic
python -X utf8 run.py --case offset --critic
```

两次运行的前七轮汇总值完全一致。没有启用额外反方时，两者都停在第七轮。启用后，只把版本、证据编号、分组名、数量和容差交给反方。它举出三种可得到相同总差的情形，生成新问题 Q1。系统在已授权的两批内选择诊断、复算并更新建议。第一组核查得甲 0、乙 0。第二组得甲 −3、乙 +1。第二次应优先查来源内部差异，两次都不能据此断言成因。一次注册不计轮次，实际完成核查才计一轮。

也可以由外部角色读取裁剪过的输入，按样例提交自己的方向假设。与下方只校验既有候选的 `--proposal` 不同，`--inquiry` 可以在指定条件下登记一个新问题和一个新检查。以下使用新库，最后一条命令才执行检查。

```text
python -X utf8 run.py --case offset --db extra.sqlite
python -X utf8 run.py --db extra.sqlite --packet
python -X utf8 run.py --db extra.sqlite --inquiry examples/inquiry.json --expected 8 --request crit-1 --steps 0
python -X utf8 run.py --db extra.sqlite
```

可把 [提案样例](examples/inquiry.json) 复制到新文件，删去“乙升、甲降”这一项，使用另一新库重试。应发现实际的变化方向没有匹配任何保留下来的情形，系统要求重新列出解释。若把甲的变化单独改成 −6 而不调整乙，便无法保持总体，宿主会拒绝提案。详见 [接口约束](contracts.md)。

## 暂缓扩大，同时让其他工作继续

以下命令使用新库，文件名可替换。预期序号包括初始委托和所有操作，只有验收的有效研究轮次计入研究进展。请在首次操作前确认本地没有与示例同名的旧库。

```text
python -X utf8 run.py --case paused --db paused.sqlite
python -X utf8 run.py --db paused.sqlite --steps 0
python -X utf8 run.py --db paused.sqlite --decision resume-transfer --expected 6 --request release-1 --note "模拟同意按原范围读取外批"
```

第一次应完成 5 轮并打印记录序号 6。第三条命令只恢复原有权限内的外批工作，随后继续到第 7 轮。以同一编号、旧序号和相同理由重送，不会重复开销。不同内容借用同一请求号将报冲突。也可在新库使用 `pause-transfer` 或 `stop`，前者仅暂停外批，后者结束整份模拟委托。

## 外部输入迟到

```text
python -X utf8 run.py --case awaiting --db late.sqlite
python -X utf8 run.py --db late.sqlite --supply examples/main.json --expected 7 --request arrive-1
```

第一次完成 5 轮并发现一次缺件，记录序号为 7。补交命令只取示例文件中的外批。原始 5 轮保留，缺件和补交都不算有效轮次，自动继续原比较。已见过的外批不能被覆盖。若要变更已经读过的材料，需建立新委托版本。这个示例只实现了首次缺失的外批到达，其他类型的材料修正需重开。

## 接收智能体提案

```text
python -X utf8 run.py --case main --db propose.sqlite --steps 3
python -X utf8 run.py --db propose.sqlite --proposal examples/proposal.json
python -X utf8 run.py --db propose.sqlite --steps 1
```

第二条命令只校验角色提交的结构化建议，不写入研究事实。校验器检查候选、假设版本、依据、三个结果的不同表述和授权边界。科学内容是否合理仍须审查。第三条按已验收材料和实际规则派工。真实系统的角色说明、消息格式、反方竞选接口和边界见 [协作接口](contracts.md)。

## 从输出定位代码

| 文件 | 应从哪里读起 |
|---|---|
| [planner.py](planner.py) | `meaningful_actions` 创建候选，`shortlist` 检查约束和排序。`put` 修改一条假设。 |
| [workflow.py](workflow.py) | `run_round` 串联派工、反方、核查与验收。`Study.step` 用请求号与期望序号提交，`verify` 检查记录。 |
| [analysis_tools.py](analysis_tools.py) | `audit_input` 检查字段和对象，`metric` 与 `recount` 用两种实现读取同一批原始行。 |
| [decisions.py](decisions.py) | `result` 根据数值更新局部主张，`brief` 从当前状态产生导师建议。 |
| [inquiry.py](inquiry.py) | `context` 组织角色可见的资料，`critic` 自动构造反例，`compile_request` 检查新提案和比较候选，`inspect` 执行并复核。 |
| [challenges.py](challenges.py) | `competition` 让不同提案在一组明示的解释下竞争，`perform` 执行被选择的补查。 |
| [schema.sql](schema.sql) | 事件、假设版本、证据、异议、导师操作及追溯视图。 |
| [fixtures.py](fixtures.py) | 14 组内置输入。仅生成输入，研究策略与案例名称分开。 |
| [sources.json](sources.json) | 本次人工整理的公开题录与目录线索。新闻、论文、原始数据和模拟数据的证据等级不能混用。 |
| [test_research.py](test_research.py)、[test_more.py](test_more.py)、[test_inquiry.py](test_inquiry.py) | 判断、权限、补交、竞争、重复请求、断点恢复及异常处理。 |
| [traces](traces) | 主线、稳定、未达标、构成解释失效、补交、恢复及两条附加反方路径的完整 JSON 快照。 |

## 数值与来源的读法

- 每批每个对象一行，误差为候选值与给定值的绝对差。平均绝对误差 MAE 越小越好。差值固定为对照 MAE 减候选 MAE。主比较阈值 1，构成核查容差 0.25，全部是为演示设置的数值，不能移用为科研、统计或医学标准。
- 逐行配对，允许行序变化。主路径用浮点求和，复核路径按键重排并用有理数重算，结果保留六位小数，允许极小的舍入差异。所有数量只描述这批合成记录，无显著性推断。
- 先验声明中的等信息、等容量及未参与选型由输入给定。本地核查无法验证真实身份、数据生成历史或实际模型容量。
- 复算报告只表明算术一致。同一批材料的多次评议、按来源重算、重新加权均不产生新样本。示例不能认定任何生物机制、具体算法或实际课题成立。
- 在 sqlite3 客户端查询 `SELECT h,v,task,ref FROM lineage ORDER BY h,v,ref` 可看原始证据的直接关联。`events.body` 包含当时的候选、完整理由、所用引用和前后变化。`events.after_state` 用于恢复。序号和摘要检查用于发现意外不一致，不能替代经身份认证的外部审计。

