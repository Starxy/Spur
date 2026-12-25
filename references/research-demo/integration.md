# 给首版开发者的接入说明

先以一份已授权的组会任务验收一条完整流程。对外部项目的判断按本次固定提交有效。每个上游程序都可以单独停用。停用后，原始数据、已确认的决定和未结作业仍由本组服务保管。

## 首版让谁调用谁

| 触发 | 第一个接手者 | 写入或检查 | 下一步 |
|---|---|---|---|
| 学生带入组会纪要 | A 课题与决策、C 上下文与权限 | 资料是否可导入，可交给哪些人和端点。本轮研究问题、负责人和改判条件 | B 接受带版本的计划，核验材料依赖 |
| 有一项材料通过验收 | G 成果与复核 | 验收记录和 `artifact.accepted` 同一事务提交 | B 查后继和当前版本。H 单独更新待办。二者都能重放 |
| 一位执行者要接手 | B 计划与派工 | 对当前代次加锁，由 C 在已核实的身份和授权快照上编包。拒绝时事务回滚 | D 先复核主机能力，再登记送达未定，然后投递 |
| 执行者需要读文件 | D 执行适配、E 工具入口 | 对照接单身份、任务包摘要、输入引用、现行授权和去向 | E 仅交付获准的具体版本，调用记录可查 |
| 需要开始长计算 | E 发出计算请求，F 作业与额度受理 | F 同时取得授权和预留，保存操作编号。在事务外联系机器 | 作业号不明先查账，明确终态后结算，只补缺的文件 |
| 两份预测到齐 | G 逐份检查后，B 派另一位复核者 | 复核者只看分组清单和逐条输出。算出结果后，交 G 核对 | 证据足以作决定时送回 A。H 展示决定和后续任务 |

`python handoff.py` 实际执行上表的中间几步。示例中一张清单会触发两个本地校验，执行端首次签收的一份回执在返回途中丢失。H 在两项交回之后才上线。见 [执行入口](handoff.py) 和 [异常测试](test_handoff.py)。在 `demo.py` 中另有作业与费用示例。两个程序使用各自的内存数据库。

### 一次派发的最小对话

1. `affected(lab, seq)` 重读 G 的验收引用、A 的版本和所有前置。只提供可尝试领取的任务号，最终是否能领取由 `Lab.claim` 判定。
2. `Admission.prepare` 在领取事务中调用 `contracts.context`。新增的授权信息不能悄悄改写任务本身。当前演示只依赖已读入内存的快照。正式使用应在提交时核对策略和材料版本，避免在数据库锁内等待模型或网络。
3. `dispatch` 比对主机能力，重查授权和任务包，再把状态变成 `uncertain`。写入成功的调用方才能真正投递。主机重复接单时应按派发编号及正文摘要去重。
4. `acknowledge` 只接受已核实通道传来的对应回执。演示用受信的本地对象表示通道。回执含 `attempt`、`generation`、`account`、`engine` 和 `packet_hash`。摘要只用来比对内容，不能证明发送者身份。收件确认只覆盖本组执行主机。是否已把指令送进原生模型，另记原生回合状态。
5. 超时后查 `reconcile`。查不到就保持未知，禁止因换传输方式重发。若终局证据表明确未接收，可以退回领取队列。撤权后，`Admission.recheck` 会阻止旧包继续读文件。已经交到外部的数据无法靠撤权收回。

正式环境保留 `probe / dispatch / observe / cancel / reconcile` 五项通用操作。`handoff.py` 的本地接收端只示范第一、二、五项。`observe` 和 `cancel` 应保留原生请求种类、位置和实际结果。计算作业的查账、停止与结算另由 [Lab](lab_core.py) 中的 `observe / request_stop / settle` 示范。会话中断不改变这三项事实。

## 能在本地直接调用的两个项目

[reuse_trial.py](reuse_trial.py) 校验文件原始字节，在临时目录启动五个完整的 Python 脚本，运行六条命令。[实测摘要](reuse_trial.json) 已随包保存。仅使用合成表和稿件，没有模型、公开检索或对外发送。复跑方法见 [README](README.md)。该联调和 63 个分支观察、97 个本组测试分别统计。

### 见地提供科研工作步骤和初检

| 在临时目录中使用的命令参数 | 本轮观察 | 接入本组的位置 |
|---|---|---|
| `prior_search.py "group split" --json unused.json` | 没有选择联网。进程成功，文件未创建 | 将“未检索”单列。确实获准外发后才加 `--online`，按来源检查 `rows` 和 `failed`。[不带联网参数时不查询也不写文件](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L123-L140) [逐项记录失败以及有候选时的退出码](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L149-L182) |
| `prepare_packet.py packet.md prompt.md draft.md` | 只生成本地材料包 | C 先审核读写位置、内容和去向。生成文件不代表获准外发。[明示文件、材料标记和排他新建](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/scripts/prepare_packet.py#L8-L41) |
| `number_trace.py draft.md --source readout.tsv` | 实查 1 项，未命中 0 项 | G 统计应核对的主张数量。遇到“准确率为97%”一类可能漏数的情况，必须显示覆盖缺口。[数字边界、比例换算与舍入](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L24-L49) [输出实际检查数和缺项](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L90-L103) |

见地的项目页适合展示“目前为什么这样想”。A 单独保存此前的预期、实际观察、谁改判与哪条证据改变了方向。H 可以按最新记录重建页面。[预先保存改判条件再追加观察](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L17-L28)

### ARIS 提供路由和评审规则

| 在临时目录中使用的命令参数 | 本轮观察 | 接入本组的位置 |
|---|---|---|
| `reviewer_route.py --project . --host codex --tier regular` | 未放项目配置，返回 `native` | 只读解析。`backend`、`transport`、`fresh_tool` 和 `continuation_tool` 用作候选。C、D 核对本机能力后再执行。[选择优先级、配置继承与原生委派](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L65-L103) [返回的工具名和命令行参数](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L114-L146) |
| `evidence_check.py . --source readout.tsv --value 84%` | `verified` | 只证明这个文件中出现过该值。[按路径或通配符定位数值并报告状态](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/evidence_check.py#L130-L164) |
| `evidence_check.py . --batch requested.json` | 一个 `verified` 和一个 `unparseable`，进程返回 0 | 必须对照输入清单逐一检查子项、缺项、未运行和不可解析。[多条数据预检及命令行入口](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/evidence_check.py#L167-L207) |

运行评审时，原始裁决与本组验收分开写入。本轮即便 `decision=stop`，仍可能有 `acceptance_status=provisional`。G 检查覆盖范围、身份和底层材料。A 记录课题是否继续。[完成范围、同族暂定与跨族接受](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L334-L373) [记录裁决标识和核对模型家族](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L229-L274)

### 两个初筛结果都正常，稿件仍然写错

临时来源文件只有 A 组 63%、B 组 84%。稿件却写“甲组的准确率为 84%”。上面的两个工具按数字是否出现进行检查，均能找到。随后把同一张表转为带分组和行键的小数比例，用 [contracts.check_claim](contracts.py) 对照已登记的稿件位置和显示规则，得到如下结果。

| 给 G 的输入 | 结果 | 处理 |
|---|---|---|
| 甲组、row-A、84% | `display mismatch` | 驳回。检查分组、口径和稿件位置 |
| 甲组、row-A、63% | `cell_matches` | 允许引用这个单元格。尚未核实整段论证 |

示例显式登记稿件主张，没有自动理解中文或抽取全文。映射成比例时只做单位转换。真实数据还需回到分子、分母、样本定义和原始作业。


## 三个需要单独接入的项目

下列是按固定提交阅读得到的接入建议。Oleafly 的 SQL、Hapi 的部分函数、DeerFlow 的工厂分支有[局部观察](observations.md)。未运行这些完整程序或访问个人账号。下方片段只用于说明集成边界。

### Oleafly 放在 E，论文副本交给它

对安装版可执行程序采用下列参数。`paper-copy` 表示本次派发新建的受限副本，不能传入导师原目录或用户任意拼接的路径。每行是一种入口。

```text
oleafly -C paper-copy check --format json --no-build-output
oleafly -C paper-copy mcp --bridge never
```

- 第一行只查源文件。区分程序故障、预检问题和没有运行的 `app_only_rules`。若希望阈值影响进程返回码，另配置 `--exit-code` 及 `--fail-on`。[指定其他项目目录](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L51-L57) [命令行预检参数及桌面端专有规则](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L502-L520) [预检的退出码与定位单位](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L522-L525)
- 第二行提供标准输入输出上的 MCP 服务。连接后才确认具体工具与参数版本。只转给模型 C 准许的子集。即使 `cite_lookup` 标明只读，也要另查关键词去向。[命令行以标准输入输出提供独立 MCP 服务](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L308-L320) [按项目判断是否桥接桌面](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/commands/mcp_cmd.rs#L112-L158) [题录工具为只读且接触外部注册库](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/mcp/tools.rs#L227-L238)
- 要编译时，由本组包装程序记录构建号、输入版本及返回的产物清单。编译失败时，上次可用的 PDF 不足以证明本次成功。[本组检查函数](contracts.py) 用 `check_build` 演示。[编译结果可能返回上次成功的 PDF](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/mcp/tools.rs#L356-L373)
- 研究模块读取了宿主能力，且有多个本地依赖。B 自己实现按条件更新派发代次，G 自己约束过期交付。对照 O05 至 O09，不把研究包当作通用 Python 调度库。[模块未发布，依赖四个本地包](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/Cargo.toml#L1-L21) [宿主提供项目准入、计算、通知与费用等接口](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/host.rs#L123-L166) [更新领取状态与执行代次](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L413-L444) [限制旧回执写入](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L695-L713)

### DeerFlow 只承载 D 的一类模型执行

当本组已经能提供模型对象和获准的只读工具时，可以在隔离执行进程中尝试下面的调用。此片段要求对应提交的 harness、兼容的 LangChain 对象与运行环境。本包不安装依赖。[公开导出的工厂与功能选项](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/__init__.py#L3-L39) [直接按参数装配智能体](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L73-L111) [子代理、记忆与摘要等功能的默认开关](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/features.py#L17-L41)

```python
from deerflow.agents import RuntimeFeatures, create_deerflow_agent

def build_reader(model, approved_tools, role_prompt):
    return create_deerflow_agent(
        model=model,
        tools=approved_tools,
        system_prompt=role_prompt,
        features=RuntimeFeatures(memory=False, subagent=False),
        checkpoint_channel_mode="full",
        name="project_reader",
    )
```

- 本组向 E 注册实际工具。以工厂的**最终工具集**做准入检查，包括自动加入的澄清工具。同名冲突由本组适配器拒绝。需要增加预算检查时，用 `extra_middleware` 传入兼容实例，按上游规则确定位置。传 `middleware=[]` 会替换自动装配。[校验检查点、组装中间件与工具去重](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L146-L203) [按功能装配时追加澄清工具](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L456-L475)
- 未传持久化检查点的图无法单靠线程号完成进程级恢复。确定需要托管线程后再考虑 Gateway。保留本组派发号、上游运行号、请求内容摘要和已持久化事件游标。重用运行请求的键不能替代 F 的计算操作编号。[公开请求与内部请求的键作用域不同](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L188-L220) [断流默认值、回调占位与并发策略](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/run_models.py#L29-L56) [按序补取已留存的运行事件](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L2237-L2256)
- 最小验证用本地固定响应。先给“已有原文”，再给“缺原文”，检查前者提交候选、后者产生一条待补请求。若运行环境无法封住写入和外发，就不派给该执行端。完整联调前保留人工与固定脚本入口。

### Hapi 适合作为 D 的对照实现和可选远程界面

**本组自管原生连接时**，按实际协议分别实现两个适配器。上层任务只选择能力，不把命令行参数写进研究计划。

| 本组要做的事 | Codex App Server | agy ACP |
|---|---|---|
| 启动与配置 | 受管进程完成初始化。按当前身份、目录和配置新建或恢复线程 | 启动 `agy acp`，初始化后检查实际返回的能力、工作目录和模型 |
| 投递与续接 | 保存 `threadId`、`turnId`。新输入和针对特定回合的追加分别处理 | 保存会话及本次请求对应关系。仅在明确支持时追加系统文字或运行中输入 |
| 人工决定 | 分别处理命令、文件和额外权限请求，保留请求编号和有效期 | 按能力处理工具权限及用户回答。回合结束时仍需清理或核对未决请求 |
| 能力不够 | 在产生外部影响前退回 B 选路。影响未知先查证 | 不自动降级到权限更宽或缺失必要确认的传输方式 |

对读 [Codex App Server 官方协议](https://developers.openai.com/codex/app-server/) [Antigravity 的 ACP 说明](https://antigravity.google/docs/ide/extensions/acp/) [启动 Codex 服务](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L253-L282) [线程与回合控制](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L396-L468) [启动 agy acp](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/agyAcpBackend.ts#L9-L29) [追加输入时区分发出与被接受](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L479-L495) [命令、文件和额外权限分别处理](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L395-L449) [审批请求须仍然存在](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/permissions.ts#L33-L79)。本机登录和订阅额度只作为可用性信息。是否能用、如何计费、可否给某课题使用，均按实际身份、服务能力和本组授权确认。

**改选 Hapi Hub 时**，创建会话与投递内容分两步。先确认主机具备所需能力，用 `POST /api/machines/{id}/spawn` 创建空会话。再向活跃的 `POST /api/sessions/{id}/messages` 投递正文和 `localId`。不要把两者当成一个幂等的派发接口。[创建会话的入口不接受任务正文](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/machines.ts#L223-L256) [投递消息和本地编号](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/messages.ts#L135-L167)

收到 `messages-consumed` 仍需本组接收回执。断线后看是否存在回放缺口，按需补查。若没有可核实的接收端，Hub 只做人工远程操作。人工接管前，先停止另一方对该会话的写操作。[会话关闭时补写时间和事件，明确标记未送达](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L1149-L1198) [进程、命名空间与丢失区间检查](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sse/sseManager.ts#L166-L211)

## 逐项接回真实系统

1. 用公开样例和本组现有脚本替换 `handoff.py` 的行数检查。验证撤权、错误身份和旧版任务都不能读取新材料。
2. 只接一台获准的计算机器。分别在提交前、提交后未取到回执、收到回执未取完文件时断开。检查实际作业数、成本与文件清单。未能证明终态就留给人工核实。
3. 选一个确实节省研究者时间的入口。改已有代码多，就先自管 Codex。需要对照文献多，就先用模型 API 加只读工具。另一个模型入口可以后接。
4. 用一次真实组会核对交接。换一名没看过原聊天的学生，请他从项目页说明当前问题、待补材料、已提交计算、未解决的异议和下一项决定。

引入外部源文件前，按主报告第 36 页逐包核实许可、依赖和交付方式。本包的自编示例不包含五份上游源代码。
