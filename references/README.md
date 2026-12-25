# Agent Harness 源码走查与复用边界

[项目首页](../README.md)　[Spur 架构](../docs/系统架构与技术选型.md)　[重点源码位置](重点项目源码定位.md)　[全部项目索引](index/科研智能体项目与源码索引.md)　[离线检索](index/科研智能体架构检索.html)

## 一次委托经过哪些软件

模型可以提出下一步动作。Agent Harness 指围绕模型运行的程序，负责准备上下文、调用工具、记录结果、处理中断与再次执行。它决定一个智能体怎样把任务做下去。课题正在研究什么、证据能说明什么、下一步是否值得做，仍需要课题层的设计。

以下内容来自已固定版本的源码与项目文档。DeerFlow 提供智能体运行框架，Oleafly 展示研究任务调度，Hapi 处理不同执行器的会话，OpenAI4S 将计算资源交给后台管理，见地和 ARIS 主要提供科研工作方法。它们解决的问题可以互补。每节的 Spur 方案都是设计建议。

<a id="deerflow"></a>

## DeerFlow 怎样组织一次执行

[智能体工厂](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L73-L111)接收模型、工具、系统提示、中间件和子智能体运行环境。委派子任务时，[工具过滤函数](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L964-L985)先按允许名单筛选，再排除禁止使用的工具。[上下文中间件](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/durable_context_middleware.py#L1-L22)使任务目标、已有摘要、委派记录、技能和产物索引在对话压缩后仍可使用。

**Spur 的选择**　为文献、数据、编程和复核任务分别准备上下文和工具。执行器只看到与本次任务有关的内容。课题资料的访问权限由 Spur 在读取和调用时检查。不要让另一位研究者依赖执行者的临时对话才能找到成果。

**先读的代码**　[子智能体角色提示](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L1156-L1196)、[人工工具审批](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L917-L943)、[工具产物的跨角色限制](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/artifact_registry.py#L605-L644)。优先评估工厂和中间件能否独立接入，长期课题记录由本组维护。

<a id="oleafly"></a>

## Oleafly 怎样判断哪些工作可以继续

[领取查询](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L394)筛选已请求启动、满足时间与依赖条件的任务。[领取时更新执行代次](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L413-L430)，旧执行者迟到时，[写入条件](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L695-L713)限制其改变当前状态。等待外部作业时，运行器可以[让出并发名额](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L1875-L1890)。研究任务和计算作业分别保存状态。

**Spur 的选择**　把“论文调查完成”细化成“指定版本的论文主张已经核实”。只要这个前提满足，依赖它的工作就能开始。若所需字段仍然缺失，只暂停相关分支。代码修改先交给学生查看，保留原文件。

**先读的代码**　[研究任务规格](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L133-L187)、[作业和任务记录](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L381-L389)、[隔离副本](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/isolation.rs#L125-L174)、[接受成果](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L1548-L1594)。科研任务在所查桌面版本中受[功能开关](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/README.md#L56-L59)控制，部署时需另核实际环境。重点借鉴任务生命周期，自行实现科研依赖与验收。

<a id="hapi"></a>

## Hapi 怎样接入不同编程助手

[Codex App Server 客户端](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L396-L468)区分线程与回合，分别处理启动、恢复和追加工作。[agy ACP 入口](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L1305-L1349)先判断后端是否支持恢复，再尝试继续原会话。[执行方式发生变化](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/index.ts#L17-L43)时，可用能力也会变化。跨会话派工后还要[检查任务是否送达](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L728-L788)。

**Spur 的选择**　将模型 API、Codex App Server、agy ACP 和研究生接单都放在任务包接口后面。记录同一个研究任务对应的执行器会话。模型回答、工具返回、作业完成和研究成果获采纳分别记录。

**先读的代码**　[后端方法与能力](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/types.ts#L174-L203)、[命令与文件审批](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L383-L445)、[投递核实](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L480-L503)。协议处理留在适配器内。订阅、登录方式和实际可用功能按接入环境分别核实。

<a id="openai4s"></a>

## OpenAI4S 怎样在智能体离开后接管计算

[智能体引擎](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/agent/engine.py#L244-L289)负责模型回合。[资源后端接口](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/ports.py#L53-L138)区分新建、已存在、被拒绝和结果未知。对于一次结果未知的提交，[提交函数](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/reconciler.py#L374-L419)记录状态并结束本轮。后台在[下次核查](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/reconciler.py#L420-L477)时按提交标识找回作业，有可靠证据表明原提交没有生效时才重新提交。

**Spur 的选择**　把计算作业与模型会话分开保存。任务开始前记录授权、代码版本和提交标识。导师暂停某个研究方向时，分别处理后续派工和已提交的作业。若后端无法查明提交结果，交给管理员核实。

**先读的代码**　[动作通道与内核](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/docs/architecture.md#L3-L60)、[宿主工具调用](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/host/mcp.py#L380-L413)、[资源核查循环](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/reconciler.py#L1-L31)、[后端支持范围](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/README_zh.md#L18-L24)。先借鉴作业身份和查询约定，接入集群时再评估具体后端。

<a id="insight"></a>

## 见地怎样把研究判断留在项目里

[项目页](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L3-L15)让负责会话维护当前阶段、判断与依据。[比较前的记录](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L17-L28)要求先写明当前解释、同样说得通的另一种解释，以及什么发现会改变判断。结果回来后再补写观察与修订理由。

**Spur 的选择**　把这些问题放进课题页。每项判断都有来源和修改历史，学生接手时能看到哪些路线已经尝试过。按任务选择文献检索、论文阅读或审阅技能，不让一次对话承担全部记忆。

**先读的代码**　[研究探索](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/SKILL.md#L32-L46)、[原检索脚本的数据源](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L123-L161)、[审阅材料准备](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/SKILL.md#L23-L37)。原脚本有 arXiv 和 OpenReview 的路径。生物医学文献需要补充适用的数据源。

<a id="aris"></a>

## ARIS 怎样让评审意见得到处理

[自动评审规程](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/auto-review-loop/SKILL.md#L19-L35)把独立评审、修改和再次审阅组织在一起。[路由脚本](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L62-L124)选择执行评审的后端。[评审判断逻辑](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L334-L373)检查评审完成范围和独立性，另有[停止继续修改的条件](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L417-L424)。

**Spur 的选择**　把质疑写成具体问题。谁提出异议、关联哪条科学判断、什么材料能解决它、谁负责补查，都留在课题里。复核者可以接受一份代码说明，同时保留对研究结论的异议。

**先读的代码**　[执行者与评审者的权限](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L212-L289)、[暂定状态的后续处理](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L61-L76)、[未完成验收时恢复工作](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L330-L341)。先借鉴审阅方法和角色分工，科学结论由课题组确认。

## 实际复用顺序

| 对象 | 首先采用的办法 | 由 Spur 保留的责任 |
| --- | --- | --- |
| 科研工作方法 | 改编见地项目页和 ARIS 的评审流程，保留出处 | 课题内的判断历史、异议与决定 |
| 智能体运行 | 评估 DeerFlow 角色装配和工具循环是否符合需要 | 课题权限、资料选择与成果交接 |
| 任务与执行器 | 参考 Oleafly 调度和 Hapi 会话实现，按实际后端编写适配器 | 任务依赖、派工、接续和审批 |
| 计算资源 | 采用 OpenAI4S 的作业记录和先查后重试思路 | 服务器权限、资源授权、原始输出与研究任务的关联 |

正式引入代码前，按具体组件核对许可、依赖和部署方式。版本索引见 [upstream.tsv](upstream.tsv)，字段依次为项目简称、仓库、提交、路径、文件摘要和固定链接。资料整理机上可按 `key/file` 在 `local/upstream/cited-files.zip` 找到所查文件。该快照只供查阅。
