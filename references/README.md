# 参考实现与源码定位

[项目首页](../README.md) · [开发顺序与验收](../docs/DEVELOPMENT.md) · [项目与源码索引](../docs/baseline/科研智能体项目与源码索引.md)

## 两套原型分别能说明什么

| 关心的问题 | 入口 | 具体定位 |
| --- | --- | --- |
| 成果验收后，哪些任务可以领取？ | [架构验证包](research-demo/README.md) | [任务与作业](research-demo/lab_core.py) · [交接回放](research-demo/handoff.py) · [数据库结构](research-demo/schema.sql) |
| 资料授权撤回、误引数字、版本过期如何处理？ | [接入说明](research-demo/integration.md) | [权限与数字核查](research-demo/contracts.py) · [独立复算](research-demo/review.py) |
| 新证据如何改变研究计划？ | [规划参考实现](research-planner/README.md) | [候选与排序](research-planner/planner.py) · [轮次与事件](research-planner/workflow.py) · [判断与报告](research-planner/decisions.py) |
| 反方能否添加原计划之外的检查？ | [协作接口](research-planner/contracts.md) | [提案与反例](research-planner/inquiry.py) · [反方提案样例](research-planner/examples/inquiry.json) · [测试](research-planner/test_inquiry.py) |

从仓库根目录执行 `python -X utf8 tools/check.py`。需要单独看交接结果时，运行 `python -X utf8 references/research-demo/handoff.py`。原型中的可选上游探测脚本不在默认检查内。

### 为什么保留早期失败案例

[三组计算对照](reviews/r17-comparison.json)记录了同一份 R17 委托中的三次试验。两种方法的命中数从 2 对 3 变为 3 对 3，再变为 5 对 0，计算正确，决策却始终停在 `hold`。另一个[暂停试验](reviews/r17-pause.json)显示，冻结这份委托时，训练和文献调查一起停止，其他委托仍然可派工。

这两份记录来自[架构差距评审](../docs/baseline/导师科研需求与现有架构差距评审.docx)。开发时用它们检查计划能否随证据改变，以及暂停范围能否精确到分支。后续原型提供了规则化的补查和恢复示例，真实模型仍需独立验证。

## 怎样找到对应的上游代码

1. 从[调研索引](../docs/baseline/科研智能体项目与源码索引.md#questions)按问题定位项目和行号。五个重点项目另有[逐项定位](research-demo/sources.md)和[局部验证记录](research-demo/observations.md)。
2. 在 [upstream.tsv](upstream.tsv) 中按仓库名或文件路径过滤。清单把初次走查的 505 份文件和后续精读的 162 份文件按版本与路径去重，合计 150 个仓库、565 份文件。`url` 指向当时核对的版本。
3. 在资料整理所用的电脑上，可打开 `local/upstream/cited-files.zip`，按 `key/file` 定位同一份原始文件。该压缩包仅收录引用到的文件和本地已有的部分许可说明，不具备完整工程的依赖。

| 先看哪一部分 | 对照项目 | 清单中的 key |
| --- | --- | --- |
| 课题状态、可检验预期 | [见地](../docs/baseline/科研智能体项目与源码索引.md#flow-ins) | `ins` |
| 角色、工具和上下文装配 | [DeerFlow](../docs/baseline/科研智能体项目与源码索引.md#flow-deer) | `deer` |
| 会话控制和协议适配 | [Hapi](../docs/baseline/科研智能体项目与源码索引.md#flow-hapi) | `hapi` |
| 任务领取、交接与作业编号 | [Oleafly](../docs/baseline/科研智能体项目与源码索引.md#flow-ole) | `ole` |
| 证据初筛与评审状态 | [ARIS](../docs/baseline/科研智能体项目与源码索引.md#flow-aris) | `aris` |

清单中的 `used_by` 标记引用来源。`survey` 是初次走查，`study` 是五项精读，`probe` 是局部探测，`report` 是报告，`index` 是检索与索引，`design` 是设计主文，`v1` 是需求与选型。`sha256` 按 Git 中原始文件的字节计算。

这些材料用于复查设计。若要把第三方代码引入产品，请先核对具体版本、组件许可、依赖和使用方式。
