# Spur 设计文档

**先了解执行层方向。** [智能体执行层架构评估](研发/智能体执行层架构评估.md)对照原设计和当前代码，说明哪些职责留给 Spur、哪些交给 Codex 或 Antigravity，以及怎样验证一项任务从委派到交付。两个原生执行端均待接入。

**从自己的问题开始。** [新建课题与团队研究](研发/团队研究验收.md)记录本机模型怎样根据材料选择工具、追加分工、停下来要补充材料。可以按原始文件重跑，核对每一步实际查到的内容。

**现在能跑到哪一步？** [三组短答试跑与验收](研发/短答试跑验收.md)记录了完成的流程、工具、人工决定和仍待开发的功能。[科研智能体调研](../references/科研智能体运行与验收.md)解释负责人为什么需要按证据选择下一步。

[项目首页](../README.md) · [讨论记录](讨论记录/README.md) · [开发前走查](开发前走查.md) · [参考资料](../references/README.md)

**先试[基于因果感知大语言模型的分子调控网络构建](examples/scikg/README.md)。** 从一份缺答的导出开始，核对三组短答与原文证据，决定是否扩大处理规模。后续沿同一课题检查四组网络、两项应用、复算与论文证据。此前的[血管切片](examples/vessel/README.md)和 [R17](examples/r17/README.md)保留独立的看板和材料。

**M1-05 已在本机合成课题跑通。** [科研看板](../frontend/README.md)把课题、分工、成员和团队讨论放在同一页。可追问有来源的报告、邀请不同角色、把答复或分工建议转为任务。实现与复验见[受理和查回](研发/M1-01验收.md)、[竞争领取、恢复与覆盖核查](研发/M1-02验收.md)、[真实受限诊断](研发/M1-03验收.md)、[报告验收](研发/M1-04验收.md)、[工作台与重启恢复](研发/M1-05验收.md)。尚未接入真实课题。

## 按要做的事选入口

| 我在做什么 | 先打开 | 接着核对 |
| --- | --- | --- |
| 从课题分派任务、点名几位成员讨论 | [看板和团队操作](../frontend/README.md) | [答复来源和确认分工](研发/M1-05验收.md#discussion) |
| 试一次核查并查回原件 | [工作台操作说明](../frontend/README.md) · [短答与窗口记录](examples/scikg/README.md) | [验收与保存](研发/M1-04验收.md) · [原 R17 验收数据](examples/r17/README.md) |
| 确认课题组究竟需要什么 | [导师回顾、用户纠正与设计取舍](需求依据与范围.md#sources) | [需求到功能、模块和验收的映射](需求依据与范围.md#needs) |
| 推演一次组会 | [并行处理五项委托](场景与验收.md#meeting) · [十四个场景](场景与验收.md) | [从在研课题接手，到组会决定](科研需求与工作流程.md#timeline) |
| 看自主研究会推进到哪一步 | [一次确认后接续九项工作](科研需求与工作流程.md#autonomous) | [逐步验收](examples/r17/README.md#handoff) · [没有下一项任务时](课题负责人智能体.md#continue) |
| 确认调研、编程与数据整理能否交给它 | [跨角色交接](功能规格与人机分工.md#handoffs) | [真实研究工具验收](研发/试用与故障演练.md#research-tools) |
| 评审架构 | [各模块的写入责任](系统架构与技术选型.md#modules) | [执行与提案](研发/执行与提案.md) · [并发、权限与恢复](研发/数据与并发.md) |
| 运行或复验首单 | [本地启动与测试](../backend/README.md) · [M1-01 开工单](研发/M1-01开工单.md) | [OpenAPI](contracts/m1-01.openapi.yaml) · [样例包](examples/r17/README.md) · [验收结果](研发/M1-01验收.md#checks) |
| 准备组内试用 | [真实委托与交接](研发/试用与故障演练.md#pilot) | [后续十张实施单](研发/试用与故障演练.md#tickets) · [故障演练](研发/试用与故障演练.md#drills) |

**查约定时**　开发顺序看工作单，HTTP 字段和响应看对应阶段的 OpenAPI，角色交付形状看 [诊断](contracts/diagnosis.v1.schema.json) 和 [研究提案](contracts/proposal.v1.schema.json) 两份 Schema。权限、证据、状态及业务检查不能只靠格式判断。讨论记录和旧稿用于追溯。

## 想看系统怎么用

1. [从一次试跑开始](examples/scikg/README.md)。查清为何 48 道题都有记录仍要暂停扩量，两条有出处的观察为何不能直接拼接。
2. [从一份报告进团队讨论](多智能体协作与自主规划.md#workspace)。学生查 [D04](多智能体协作与自主规划.md#d04)，导师[纠正研究方向](多智能体协作与自主规划.md#direction)。
3. [按研究工作查交付物](功能规格与人机分工.md)。这里列出[九类专业角色](功能规格与人机分工.md#roles)和[十五个科研环节](功能规格与人机分工.md#stages)，可从任一处接手。

## 想弄清负责人怎么实现

| 问题 | 设计位置 |
| --- | --- |
| 没有计划时，谁第一次调用负责人？ | [已确认的委托与 L01](课题负责人智能体.md#bootstrap) |
| 它怎么知道当前能用哪些成员？ | [角色、成员、权限、执行能力](课题负责人智能体.md#directory) |
| 三种执行端收到什么？ | [统一执行接口](系统架构与技术选型.md#executors) · [规划任务包](课题负责人智能体.md#packet) |
| 怎么让两人同时工作，谁负责真正派发？ | [结构化的分工建议和平台校验](课题负责人智能体.md#proposal) |
| 什么时候需要再问它？负责人断线后怎么办？ | [唤醒条件](课题负责人智能体.md#wake) · [同时返回和迟到结果](课题负责人智能体.md#recovery) |
| 服务、后台进程、数据库、作业怎样放在一起？ | [系统架构与技术选型](系统架构与技术选型.md#overview) · [部署与权限](系统架构与技术选型.md#deployment) |

## 想开始开发或评审

| 开发建议 | 交付标准 | 需要的约定 |
| --- | --- | --- |
| [原生智能体接入评估](DEVELOPMENT.md#runtime-integration) | 同一成员换端后，研究要求和验收口径保持不变 | [分阶段验收](研发/智能体执行层架构评估.md#acceptance) · [任务与模型接口](接口与状态约定.md#executor-contract) |
| [M1-01](DEVELOPMENT.md#m1-01) | 同一请求只受理一次，原件和任务重启可查 | [四个 HTTP 接口](接口与状态约定.md#minimum) |
| [M1-02 至 05](DEVELOPMENT.md#m1-demo) | 从真实执行端拿回可复查的缺项报告 | [执行与交付](接口与状态约定.md#executor-contract) · [任务状态](接口与状态约定.md#states) |
| [M1-06 至 07](DEVELOPMENT.md#m1-collaboration) | 追问、邀请另一角色、确认一次重查 | [纠正与冲突](接口与状态约定.md#guidance) |
| [M2](DEVELOPMENT.md#m2) | 找回真实作业 J6 | [计算提交与查回](接口与状态约定.md#jobs) |
| [M3](DEVELOPMENT.md#m3) | 首次规划、并行分工和换端接手 | [计划发布](接口与状态约定.md#plan) |
| [M4](DEVELOPMENT.md#m4) | 新证据引发下一轮判断，人的纠正生效 | [事件处理](接口与状态约定.md#events) · [负责人验收](课题负责人智能体.md#checks) |

开发顺序以[工作单](DEVELOPMENT.md)为准。执行规则以[接口与状态约定](接口与状态约定.md)为准。首个执行端、部署与授权范围见[待确认的选择](DEVELOPMENT.md#decisions)。

## 看图或查当时的讨论

[十二页 PDF，含页签和书签](../output/pdf/Spur-架构图.pdf) · [可编辑 draw.io](architecture/Spur-架构图.drawio)

[01 总体架构](architecture/01-overview.svg) · [02 执行接口](architecture/02-executors.svg) · [03 任务依赖](architecture/03-planning.svg) · [04 中断接手](architecture/04-recovery.svg) · [05 部署权限](architecture/05-deployment.svg) · [06 角色议题](architecture/06-collaboration.svg) · [07 方向纠正](architecture/07-guidance.svg) · [08 再次规划](architecture/08-lead.svg)

[09 科研路径](architecture/09-research.svg) · [10 证据追溯](architecture/10-lineage.svg) · [11 工具提案](architecture/11-proposals.svg) · [12 首次受理](architecture/12-intake.svg)

[12 月 26 日问答](讨论记录/2026-12-26.md) · [早期讨论](讨论记录/早期讨论.md) · [走查前六份旧稿](archive/2026-12-26/README.md)。逐轮原问答保存在资料整理机的 `local/讨论记录/` 中。
