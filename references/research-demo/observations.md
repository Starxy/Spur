# 局部验证记录

按仓库列出 63 项观察。结果来自固定版本的特定函数或语句。测试没有启动整套上游服务。每行链接定位到影响这项结果的主要分支。模拟条件与调用参数可查看探针脚本。

原始数据分别在 `observed_components.json`、`observed_hapi.json`、`observed.json`。下方的说明用于解释数组和退出码。返回值里的 null 表示无返回值或空值。

## Oleafly · 9 项

使用简化 SQLite 表、虚构任务和时间，执行三个源码内 SQL 字面量。

| 代码 | 条件 | 返回或观察 | 怎样解释 |
|---|---|---|---|
| [O01](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L397) | 上游只交回候选，后继尚不能领取 | `null` | 取不到记录。前置任务只进入待审。 |
| [O02](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L397) | 上游完成后解锁后继 | `"down"` | 前置完成后，查询可选中 down。 |
| [O03](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L397) | 到期边界和执行者范围 | `["down","later"]` | 按时钟 10 和 11 查询，先取 down，后取 later。另一种归属未入选。 |
| [O04](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L397) | 续办先于新的到期任务 | `"carry"` | 有待接续信息的 carry 优先。 |
| [O05](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L413-L444) | 重复领取同一任务影响的行数 | `[1,0]` | 两次领取分别影响 1 行和 0 行。 |
| [O06](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L413-L444) | 执行代次递增并保留前次号 | `[5,4]` | 新代次是 5，续接来源是 4。 |
| [O07](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L695-L713) | 旧代次完成不能更新当前任务 | `0` | 代次 4 回写 0 行，现行代次为 5。 |
| [O08](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L695-L713) | 已请求取消后拒收当前完成回执 | `0` | 代次正确，已请求取消，回写仍为 0 行。 |
| [O09](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L695-L713) | 正常完成只进入一次待审 | `[1,0,"awaiting_review"]` | 在未请求取消的对照中，两次更新影响 1 行和 0 行，最后待审。 |

## Hapi · 17 项

提取固定行段中的 TypeScript 函数和方法。版本、消息持久化和发布由本地替身提供。

| 代码 | 条件 | 返回或观察 | 怎样解释 |
|---|---|---|---|
| [H01](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyVersion.ts#L52-L90) | 模拟 CLI 版本 unknown，是否走流式回退 | `true` | 无可识别版本，Hapi 选旧传输。 |
| [H02](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyVersion.ts#L52-L90) | 模拟 CLI 版本 1.5.0-rc1，是否走流式回退 | `true` | 预发布版本没有达到 1.5.0 正式门槛。 |
| [H03](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyVersion.ts#L52-L90) | 模拟 CLI 版本 1.5.0，是否走流式回退 | `false` | 先试 ACP。这里不启动进程。 |
| [H04](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyVersion.ts#L52-L90) | 模拟 CLI 版本 1.5.26，是否走流式回退 | `false` | 先试 ACP。能否提供更多工具还要看另一项判断。 |
| [H05](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/systemPrompt.ts#L13-L45) | 模拟 agentInfo null，工具数量和是否提供跨会话派工 | `[3,false]` | 数组中是 Hapi 工具数量及是否包含 spawn_peer。未知版本只给三个。 |
| [H06](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/systemPrompt.ts#L13-L45) | 模拟 agentInfo 1.5.26，工具数量和是否提供跨会话派工 | `[3,false]` | 这里传入的是 agentInfo 的模拟值，与命令行探测分开。 |
| [H07](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/systemPrompt.ts#L13-L45) | 模拟 agentInfo 1.5.27-beta，工具数量和是否提供跨会话派工 | `[3,false]` | 预发布版不足以打开同伴工具。 |
| [H08](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/systemPrompt.ts#L13-L45) | 模拟 agentInfo 1.5.27，工具数量和是否提供跨会话派工 | `[7,true]` | 1.5.27 正式版返回七项，其中包含跨会话派工。 |
| [H09](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/systemPrompt.ts#L13-L45) | 模拟 agentInfo 1.5.27+build，工具数量和是否提供跨会话派工 | `[7,true]` | 正式版附构建信息仍可通过该分支。 |
| [H10](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L58-L92) | 拒绝命令和终止回合的响应不同 | `["decline","cancel"]` | Hapi 把拒绝单个命令和结束回合映射到不同答复。 |
| [H11](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L58-L92) | 单轮授权和会话授权的生效范围 | `["turn","session"]` | 先看单回合，再看会话授权。 |
| [H12](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L58-L92) | 拒绝权限后返回空授权 | `{"network":null,"fileSystem":null}` | 拒绝后不授予请求中的网络权限。 |
| [H13](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L1149-L1198) | 会话关闭时普通即时消息会被补记，三种特殊消息除外 | `["ordinary"]` | 模拟存储里有四条即时消息，只有普通消息被补写时间。 |
| [H14](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L1149-L1198) | 执行端未收到的消息也可能发出 consumed 事件 | `[false,25,"messages-consumed"]` | 三个字段依次为送达标志、补写时间和发出事件。仅有事件不足以确认执行者已读。 |
| [H15](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L312-L327) | 补记时间的消息在队列查询中也显示 invoked | `[{"localId":"ordinary","invokedAt":25}]` | 仅按 invokedAt 分类的队列结果可包含被补写的普通消息。 |
| [H16](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L92-L108) | 普通消息投影不含独立送达标记 | `[25,false]` | 时间字段仍可见，独立的 agentDelivered 字段未出现在此视图。 |
| [H17](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L312-L327) | 派发中同时列入待确认集合 | `[["case"],["case"]]` | 同一派发中编号出现在派发中、待确认两个集合。不能对两个集合分别重发。 |

## DeerFlow · 10 项

提取运行请求幂等范围与工厂函数。身份、功能装配和建图使用替身。

| 代码 | 条件 | 返回或观察 | 怎样解释 |
|---|---|---|---|
| [D01](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L188-L220) | 同一用户、线程和键产生相同作用域 | `true` | 首尾空格去除后，相同用户与线程得到同一作用域。 |
| [D02](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L188-L220) | 普通用户换线程或换用户不会合并 | `[false,false]` | 第一项换线程，第二项换用户，两次均不相同。 |
| [D03](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L188-L220) | 内部调用以拥有者为范围，跨线程遇到同键 | `true` | 此例提供模拟内部身份，换线程仍得相同作用域。没有调用真正的运行服务。 |
| [D04](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L188-L220) | 没有键时不生成作用域 | `null` | 未给幂等键，返回空值。 |
| [D05](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L188-L220) | 空白键被拒绝 | `422` | 全空格键在作用域函数内触发 422 分支。 |
| [D06](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L146-L203) | 模拟注入同名及新工具，显式传入的同名工具优先 | `[["read","extra"],true]` | 替身注入 read 与 extra。显式传入的 read 保留，extra 被添加。 |
| [D07](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L146-L203) | 显式空中间件列表绕开自动装配 | `[1,[],1]` | 数组依次为自动装配累计调用数、实际中间件、工具数量。前次已装配一次，此次不再调用。 |
| [D08](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L146-L203) | 同时传入 features 与完整 middleware | `"ValueError"` | 完全接管中间件和按功能生成默认链不能同时用。 |
| [D09](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L146-L203) | 将 delta 持久化直接交给低层工厂 | `"ValueError"` | 低层工厂不接收 delta 与持久检查点的这个组合。 |
| [D10](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L146-L203) | 子委派未启用就传入子任务运行时 | `"ValueError"` | 未启用子委派就传入运行时会被拒绝。 |

## ARIS · 15 项

以语法树提取经过核对的函数，不加载上游工作环境。评审输入和队列状态为模拟，未连接模型。

| 代码 | 条件 | 返回或观察 | 怎样解释 |
|---|---|---|---|
| [P13](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L65-L103) | Codex 宿主请求 Codex 评审 | `"native"` | 同宿主的 Codex 路由返回 native，未实际调用子会话。 |
| [P14](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L65-L103) | 另一宿主请求 Codex 评审 | `"codex-mcp"` | Claude Code 宿主选 Codex，路由返回 codex-mcp。工具是否存在仍需另查。 |
| [P15](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L65-L103) | 临时换评审，不沿用原后端模型 | `["inline","antigravity",false]` | 三项依次为选择来源、后端、是否沿用旧模型。显式切换后端时不复制旧模型配置。 |
| [P16](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L334-L373) | 同族完整复核且评分达标 | `["stop","provisional"]` | 模拟 antigravity 分支，评分 8、完成且范围齐、同族。停止和接受是两个维度。 |
| [P17](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L334-L373) | 异族完整复核且评分达标 | `["stop","accepted"]` | 评分和范围相同，改为不同模型家族。此例只证明策略判断。 |
| [P18](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L334-L373) | 异族高分但复核范围不全 | `["review_unavailable","provisional"]` | 评分 9，但范围不全。高分不能补全检查。 |
| [P19](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L188-L210) | 文字肯定但分数未到阈值 | `["continue","provisional"]` | 评分 5，文字为 ready，仍未达到正向条件。 |
| [P20](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L417-L424) | 普通 Codex 路线达到正向停止条件 | `["stop","provisional"]` | 普通 Codex 兼容路径可停止，接受状态仍为暂定。 |
| [P21](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L61-L76) | 默认策略与设定暂定可推进策略 | `[false,true]` | 默认策略不把暂定项算成可跳过，显式允许后才会跳过。 |
| [P22](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/iteration_log.py#L95-L119) | 连续无新发现次数取一、二、四时的建议 | `["none","structural","human"]` | 连续无新发现分别为 1、2、4 次。该函数只给建议。 |
| [P23](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L211-L229) | 上游仅有 stuck，按原更新规则推进后检查下游 | `[true,1]` | 阶段满足结束条件。按源码规则更新状态后出现一个可派后继。用例没有启动队列。 |
| [P24](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L284-L310) | 已有 CSV 命中输出模式，未启动任何计算 | `"completed"` | 临时目录已有 CSV。未启动计算，输出模式已令状态函数返回 completed。 |
| [P25](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/evidence_check.py#L130-L164) | 来源中另一组存在同值 | `"verified"` | 文件只要别处出现相同的 0.843，检查就可能返回 verified。该函数未验证主张中的组名。 |
| [P26](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/evidence_check.py#L130-L164) | 只提供比例时按百分数查精确值 | `"value_not_found"` | 来源是 0.843，此处搜索 84.3% 未命中。与见地脚本的数值规则不同。 |
| [P27](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/evidence_check.py#L130-L164) | 引用的文件缺失 | `"path_missing"` | 指定位置没有文件，返回 path_missing。 |

## 见地 · 12 项

在临时目录调用三个完整脚本的主函数。两个外部查询函数均已替换。

| 代码 | 条件 | 返回或观察 | 怎样解释 |
|---|---|---|---|
| [P01](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L123-L140) | 未启用联网，只请求输出文件 | `[0,false]` | 依次为退出码和输出文件是否存在。仅指定文件而未授权联网，程序返回 0，但不执行查询。 |
| [P02](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L149-L182) | 替身返回一路超时、一路命中 | `[0,1,1]` | 依次为退出码、候选数和失败项数。查到部分候选时，退出码可以为 0。 |
| [P03](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L149-L182) | 两个来源替身都超时 | `[1,0,2]` | 所有来源都失败时没有候选，返回 1。公共服务由两个本地函数代替。 |
| [P04](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/scripts/prepare_packet.py#L8-L41) | 明示材料并新建文件 | `[0,true]` | 返回 0，生成的包内明确标记材料为待审数据。 |
| [P05](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/scripts/prepare_packet.py#L8-L41) | 对同名输出再次写入 | `[2,true]` | 同名输出被拒绝，旧文件未改变。 |
| [P06](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/scripts/prepare_packet.py#L8-L41) | 隐藏材料名被拒绝 | `2` | 使用隐藏材料名时参数检查失败。 |
| [P07](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L24-L49) | 比例 0.843 和稿中 84% | `[0,1,0]` | 数组为退出码、已查数字数、未命中数。允许比例换算与显示舍入。 |
| [P08](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L90-L103) | 独立数字 97% 无来源 | `[1,1,1]` | 数字前有空格，可以发现 97% 没有来源。 |
| [P09](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L24-L49) | 中文紧邻数字，稿中为“准确率为97%” | `[0,0,0]` | 数字紧接汉字时，边界判断使已查数为 0，脚本返回 0。 |
| [P10](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L24-L49) | 甲组主张 84%，只有乙组是 84% | `[0,1,0]` | 数值出现于另一组也可命中。必须另外核对行键与分组。 |
| [P11](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L52-L76) | 小整数、年份被略过 | `[0,0,0]` | 过滤小整数和年份后，已查数为 0。 |
| [P12](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L52-L76) | 精确分数不可被两个散落数字代替 | `[1,1,1]` | 需要原分数字面匹配。分子、分母散落在文件里不足以通过。 |
