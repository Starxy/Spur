# 课题组科研智能体架构验证包

本包回答一个具体问题。组会后已经提交了计算，导师改了比较条件，交接学生时还丢过一次回执。哪些结果仍能用，谁可以复核，钱还够不够？

示例采用虚构的课题、账号、数据与回执。不会发起网络查询、启动模型、登录账号或提交真实作业。可以只读材料，也可以在本机复跑。

## 先用五分钟走一遍

1. 解压后在 `research-demo` 目录打开终端。建议 Python 3.12 或以上。演示和 97 个本组测试只用标准库，无需安装第三方包。
2. 运行下面四个命令。Windows 也可把 `python` 替换为已安装的 `py -3`。
3. 对照 [R17 的交接与接口说明](walkthrough.md) 查看输入、费用与决定。收集的 63 个外部项目局部观察另见 [observations.md](observations.md)。

```text
python -X utf8 demo.py
python -X utf8 review.py
python -X utf8 handoff.py
python -X utf8 -m unittest discover -v
```

第一条打印七步，不修改磁盘上的样例。第二条从 [R17.json](R17.json) 中的三份材料复算，应显示 `{"J6": 2, "J7": 3}`。第三条演示工作台离线时的两项检查，丢失回执后通过查询恢复，host_calls 应为 2。第四条应显示 `Ran 97 tests` 和 `OK`。需要查看新生成的全部记录时运行 `python -X utf8 demo.py --json`。

## 接入与复用

- [接入说明](integration.md) 按接口解释哪些可以直接调用，哪些只能借鉴。附版本化任务包、命令行参数和 DeerFlow 工厂示例。
- [命令行联调结果](reuse_trial.json) 演示见地和 ARIS 同时找到数字，组别却仍然错误。原始表是甲组 63%、乙组 84%。G 按行核验后拒绝“甲组 84%”，改回 63% 时通过。

## 从问题找文件

| 想检查什么 | 从哪里看 |
|---|---|
| 为什么先拿到文献，计算却在等待 | [demo.py](demo.py) 的 T1、T2 和 [lab_core.py](lab_core.py) 的 claim |
| 为什么 A2 可以接手 J6 | [schema.sql](schema.sql) 分开存派发与作业。检查 operation、reserve、send_once、observe |
| 消息不确定、任务取消、迟到文件、超支 | [test_lab.py](test_lab.py) 共 48 个测试，含 SQLite 双连接和关闭再打开 |
| 指定目录、权限范围、跨项目授权和数据外发 | [contracts.py](contracts.py) 的 context 与 [test_contracts.py](test_contracts.py) 的 Scope |
| 文献游标和稿件数字 | [test_contracts.py](test_contracts.py) 的 Provenance。两个测试类共 19 项 |
| 重复行、错组、过期、缺材料和复算 | [review.py](review.py) 和 [test_review.py](test_review.py) 的 12 项 |
| 验收后的派工和接单 | [handoff.py](handoff.py) 和 [test_handoff.py](test_handoff.py) 共 18 项，含工作台未上线、重复回执、撤权和旧版 |
| 指定上游函数在哪个提交 | [sources.md](sources.md) 与 [sources.json](sources.json) 共 355 处仓库定位和 5 个外部参考链接 |
| 做过哪些上游局部测试 | [observations.md](observations.md)，按仓库列出条件、返回与边界 |

## 可选复跑上游局部用例

普通阅读和本组 97 项测试不需要上游文件。可选脚本会提取并执行指定版本的上游代码片段，属于额外的源码核验。请在隔离的临时工作目录中使用自己核过的固定版本，勿传入私人资料或账号配置。

- [probe_sources.json](probe_sources.json) 给出 ARIS、见地所需的九个完整文件的仓库、提交、相对路径和原始 SHA-256。
- [probe_components.json](probe_components.json) 指定另外三个项目所需的九个文件。Git 工作树若把 LF 转为 CRLF，会因字节不同而拒绝执行。使用仓库中提交的原始字节，无需更改全局 Git 设置。
- 仅需按相对路径放好所列文件。下面用同级目录中名称为 `ole`、`deer`、`hapi`、`aris` 和 `ins` 的五个源码根目录示例。目录名可替换为实际路径。Hapi 使用支持 stripTypeScriptTypes 的 Node.js 24。
- 脚本不会下载代码或启动上游应用。第一条命令会创建并回收临时目录。脚本核验文件摘要后，仅运行列出的语句或函数。测试替身及输入均写在相应脚本内。Node 的 vm 仅用于执行提取的方法，不能用它代替操作系统隔离。

```text
python -I -B -S -X utf8 upstream_probe.py --aris ../aris --ins ../ins
python -I -B -S -X utf8 probe_components.py --ole ../ole --deer ../deer
node probe_hapi.cjs ../hapi
```

三条命令依次输出 27、19、17 条 JSON 记录，期望结果分别保存在 [observed.json](observed.json)、[observed_components.json](observed_components.json)、[observed_hapi.json](observed_hapi.json)。用例不一致时脚本抛出错误。它们测的是所列分支，不代表五个上游项目通过了端到端验收。

## 可选复跑命令行联调

在本包目录下执行 [reuse_trial.py](reuse_trial.py)，使用上一节同样的两个源码根目录和清单。共读取五个完整的 Python 源文件，核实字节后复制到当前目录下的临时子目录，启动六次隔离的 Python 命令，退出时回收临时目录。五个脚本是见地的 prior_search、prepare_packet、number_trace 和 ARIS 的 reviewer_route、evidence_check。全部使用合成数据，检索未加联网开关。脚本没有启动模型。

```text
python -I -B -S -X utf8 reuse_trial.py --aris ../aris --ins ../ins
```

这次命令行联调独立于 63 个局部用例。复跑输出应与 [reuse_trial.json](reuse_trial.json) 一致。

## 适用范围

本地模型假定宿主可信。程序收到的身份、时间、远端确认证据与文件权限均由本地测试提供。SQLite 的写事务、单机时钟、整数额度和合成回执用于讨论状态约束。真正的用户认证、进程隔离、对象存储、文件传输、队列接口、外部服务结算和实际通知均需另外接入。研究版本只允许一条当前分支，每项计算任务一个作业，一轮一项决定。

[SHA256SUMS.txt](SHA256SUMS.txt) 记录本包其他文件的校验和。包内没有五个项目的源文件、个人书签或真实账号数据。
