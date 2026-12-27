# 附录　现有智能体与执行工具

[科研智能体运行与验收](科研智能体运行与验收.md)对照科研系统论文、失败案例和工程资料，说明哪些事实可以自动复算，哪些解释需要研究者复核。

[项目首页](../README.md)　[Spur 架构](../docs/系统架构与技术选型.md)　[科研智能体项目清单](科研智能体项目清单.md)　[项目排行](科研智能体项目排行.md)　[重点源码位置](重点项目源码定位.md)　[原项目与源码索引](index/科研智能体项目与源码索引.md)　[离线检索](index/科研智能体架构检索.html)

## 如何使用这份附录

当开发中出现具体问题时，可以按下表查找一种已有做法。所列项目都只是固定版本的实现样本。它们没有被指定为 Spur 的基础框架、依赖项、开发顺序或科研判断标准。课题组的实际任务、材料和授权决定是否采用其中任何一项。

| 开发时遇到的问题 | 可查阅的样本 | 需要本组另外判断的事项 |
| --- | --- | --- |
| 工具和上下文如何按任务配置 | DeerFlow | 如何只提供与本次问题相关且允许访问的原件 |
| 等待中的任务如何接续，旧回执如何识别 | Oleafly | 哪种研究前提已经满足，哪些成果仍可使用 |
| 不同执行协议怎样保存会话 | Hapi | 若执行端不能落实权限隔离，任务交给谁 |
| 中断后在哪找回计算作业 | OpenAI4S | 组内计算环境实际提供的查询和取消能力 |
| 如何写下改变判断的条件 | 见地 | 怎样保留不同解释、修订历史和负责人决定 |
| 如何组织外部评审与返工 | ARIS | 什么构成独立复核，谁负责关键科学判断 |

Agent Harness 通常负责模型上下文、工具调用、执行回执和中断处理。其职责覆盖一次执行中的部分工作。科研问题怎样提出、何时改变研究方向、谁可以决定某项主张成立，见正文的协作与架构设计。

## 早期讨论的接入选择

| 候选方式 | 可挂接的能力接口 | 接入前需要确认 |
| --- | --- | --- |
| LLM API | 模型推理接口，由本组组织受控工具循环 | 允许发送的材料、结构化输出能力、工具调用与授权范围 |
| Codex App Server | 任务执行接口，适配原生线程、回合和回执 | 实际版本的审批、隔离、恢复能力及身份使用范围 |
| agy ACP | 任务执行接口，按实际后端声明能力 | 会话恢复、中途追加要求、工具权限和断开后的状态查询 |
| 组内计算或人工接单 | 计算作业接口，或研究者直接领取与交付 | 运行环境能否查回原请求，接单人如何留下可复核的原件 |

这些是既有对话提出的候选路径。具体产品的当前能力、许可、额度和部署条件需在选用时核实。不能假定各执行端功能等价，也不把成员的个人订阅当作组内公共基础设施。

<a id="deerflow"></a>

## DeerFlow 怎样组织一次执行

[智能体工厂](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L73-L111)接收模型、工具、系统提示、中间件和子智能体运行环境。委派子任务时，[工具过滤函数](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L964-L985)先按允许名单筛选，再排除禁止使用的工具。[上下文中间件](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/durable_context_middleware.py#L1-L22)使任务目标、已有摘要、委派记录、技能和产物索引在对话压缩后仍可使用。

**相关位置**　[子智能体角色提示](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L1156-L1196)、[人工工具审批](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L917-L943)、[工具产物的跨角色限制](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/artifact_registry.py#L605-L644)。

<a id="oleafly"></a>

## Oleafly 怎样判断哪些工作可以继续

[领取查询](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L394)筛选已请求启动、满足时间与依赖条件的任务。[领取时更新执行代次](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L413-L430)，旧执行者迟到时，[写入条件](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L695-L713)限制其改变当前状态。等待外部作业时，运行器可以[让出并发名额](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L1875-L1890)。研究任务和计算作业分别保存状态。

**相关位置**　[研究任务规格](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L133-L187)、[作业和任务记录](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L381-L389)、[隔离副本](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/isolation.rs#L125-L174)、[接受成果](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L1548-L1594)。科研任务在所查桌面版本中受[功能开关](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/README.md#L56-L59)控制，部署时需另核实际环境。

<a id="hapi"></a>

## Hapi 怎样接入不同编程助手

[Codex App Server 客户端](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L396-L468)区分线程与回合，分别处理启动、恢复和追加工作。[agy ACP 入口](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L1305-L1349)先判断后端是否支持恢复，再尝试继续原会话。[执行方式发生变化](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/index.ts#L17-L43)时，可用能力也会变化。跨会话派工后还要[检查任务是否送达](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L728-L788)。

**相关位置**　[后端方法与能力](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/types.ts#L174-L203)、[命令与文件审批](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L383-L445)、[投递核实](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L480-L503)。

<a id="openai4s"></a>

## OpenAI4S 怎样在智能体离开后接管计算

[智能体引擎](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/agent/engine.py#L244-L289)负责模型回合。[资源后端接口](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/ports.py#L53-L138)区分新建、已存在、被拒绝和结果未知。对于一次结果未知的提交，[提交函数](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/reconciler.py#L374-L419)记录状态并结束本轮。后台在[下次核查](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/reconciler.py#L420-L477)时按提交标识找回作业，有可靠证据表明原提交没有生效时才重新提交。

**相关位置**　[动作通道与内核](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/docs/architecture.md#L3-L60)、[宿主工具调用](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/host/mcp.py#L380-L413)、[资源核查循环](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/reconciler.py#L1-L31)、[后端支持范围](https://github.com/PKU-YuanGroup/OpenAI4S/blob/b74bc1298281b71ec7b381715055c6e261f5cbff/openai4s/orchestration/README_zh.md#L18-L24)。

<a id="insight"></a>

## 见地怎样把研究判断留在项目里

[项目页](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L3-L15)让负责会话维护当前阶段、判断与依据。[比较前的记录](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L17-L28)要求先写明当前解释、同样说得通的另一种解释，以及什么发现会改变判断。结果回来后再补写观察与修订理由。

**相关位置**　[研究探索](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/SKILL.md#L32-L46)、[原检索脚本的数据源](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L123-L161)、[审阅材料准备](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/SKILL.md#L23-L37)。原脚本有 arXiv 和 OpenReview 的路径。生物医学文献需要补充适用的数据源。

<a id="aris"></a>

## ARIS 怎样让评审意见得到处理

[自动评审规程](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/auto-review-loop/SKILL.md#L19-L35)把独立评审、修改和再次审阅组织在一起。[路由脚本](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L62-L124)选择执行评审的后端。[评审判断逻辑](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L334-L373)检查评审完成范围和独立性，另有[停止继续修改的条件](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L417-L424)。

**相关位置**　[执行者与评审者的权限](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L212-L289)、[暂定状态的后续处理](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L61-L76)、[未完成验收时恢复工作](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L330-L341)。

## 版本与出处

正式引入代码前，按具体组件核对许可、依赖和部署方式。版本索引见 [upstream.tsv](upstream.tsv)，字段依次为项目简称、仓库、提交、路径、文件摘要和固定链接。资料整理机上可按 `key/file` 在 `local/upstream/cited-files.zip` 找到所查文件。该快照只供查阅。
