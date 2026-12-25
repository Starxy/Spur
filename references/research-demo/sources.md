# 五个项目的固定源码位置

355 处定位覆盖 162 个文件。每一处都按固定提交对照过文件和行号。文件中有实现、测试、文档、配置和许可。表格中同一位置只保留一条。来源清单的机器可读版为 `sources.json`，含提交号和原始文件 SHA-256。

用编辑器查找文件名或定位编号。外部链接需要网络，离线阅读和复跑演示无需打开它们。

## Oleafly

[Oleafly/Oleafly](https://github.com/Oleafly/Oleafly/tree/c115cc4a611ea075bf754fd1ad17075083fbc640) · `c115cc4a611ea075bf754fd1ad17075083fbc640`

共 32 份文件，85 个位置。

| 定位编号 | 查证的分支 | 固定版本文件及行号 |
|---|---|---|
| `ole.1` | 功能开关与副本 | [README.md · L56–59](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/README.md#L56-L59) |
| `ole.2` | 内置与 ACP 注册 | [src-tauri/src/agent/task_runtime.rs · L432–462](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent/task_runtime.rs#L432-L462) |
| `ole.3` | 运行器接口 | [crates/oleafly-research/src/scheduler.rs · L49–58](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L49-L58) |
| `ole.4` | 研究任务规格 | [crates/oleafly-research/src/model.rs · L133–187](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L133-L187) |
| `ole.5` | 阶段与状态 | [crates/oleafly-research/src/model.rs · L11–32](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L11-L32) |
| `ole.6` | SQLite 存储 | [crates/oleafly-research/src/store/mod.rs · L165–181](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L165-L181) |
| `ole.7` | 到期、依赖与续办优先 | [crates/oleafly-research/src/store/mod.rs · L370–394](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L394) |
| `ole.8` | 领取时更新执行代次 | [crates/oleafly-research/src/store/mod.rs · L413–430](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L413-L430) |
| `ole.9` | 调度与执行器选择 | [crates/oleafly-research/src/scheduler.rs · L824–869](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L824-L869) |
| `ole.10` | 任务上下文及计划期权限 | [crates/oleafly-research/src/scheduler.rs · L1381–1414](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L1381-L1414) |
| `ole.11` | Codex 经过桥接 | [src-tauri/src/acp/builtin_agents.rs · L36–47](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/acp/builtin_agents.rs#L36-L47) |
| `ole.12` | Antigravity 直接走 ACP | [src-tauri/src/acp/builtin_agents.rs · L185–195](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/acp/builtin_agents.rs#L185-L195) |
| `ole.13` | 后台任务验证名单 | [src-tauri/src/acp/catalog.rs · L1198–1200](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/acp/catalog.rs#L1198-L1200) |
| `ole.14` | 按系统限制任务 | [src-tauri/src/acp/catalog.rs · L1227–1260](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/acp/catalog.rs#L1227-L1260) |
| `ole.15` | 运行时检查入口 | [src-tauri/src/acp/runtime.rs · L1351–1356](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/acp/runtime.rs#L1351-L1356) |
| `ole.16` | 内置模型适配 | [crates/oleafly-agent/src/wire/mod.rs · L603–640](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-agent/src/wire/mod.rs#L603-L640) |
| `ole.17` | 内置任务循环 | [crates/oleafly-research/src/builtin.rs · L895–938](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/builtin.rs#L895-L938) |
| `ole.18` | 作业唤醒 | [crates/oleafly-research/src/prompt.rs · L154–181](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/prompt.rs#L154-L181) |
| `ole.19` | 命令审批与 MCP | [src-tauri/src/agent/task_runtime.rs · L615–646](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent/task_runtime.rs#L615-L646) |
| `ole.20` | 选用 Skill 时的材料 | [src-tauri/src/agent/task_runtime.rs · L99–139](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent/task_runtime.rs#L99-L139) |
| `ole.21` | 助手内联装载技能的原因 | [src-tauri/src/acp/skill_block.rs · L1–15](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/acp/skill_block.rs#L1-L15) |
| `ole.22` | ACP 续办失败时的回退 | [src-tauri/src/agent/task_runtime.rs · L686–720](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent/task_runtime.rs#L686-L720) |
| `ole.23` | 按续办结果组装提示 | [src-tauri/src/agent/task_runtime.rs · L917–934](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent/task_runtime.rs#L917-L934) |
| `ole.24` | 接手原因与记录 | [crates/oleafly-research/src/prompt.rs · L117–139](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/prompt.rs#L117-L139) |
| `ole.25` | 等待期让出并发名额 | [crates/oleafly-research/src/scheduler.rs · L1875–1890](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L1875-L1890) |
| `ole.26` | 让出与尝试取回名额 | [crates/oleafly-research/src/scheduler.rs · L240–259](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L240-L259) |
| `ole.27` | 等待审批时暂停计时 | [crates/oleafly-research/src/approvals.rs · L88–108](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/approvals.rs#L88-L108) |
| `ole.28` | 计划文件检查 | [crates/oleafly-research/src/scheduler.rs · L1673–1686](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L1673-L1686) |
| `ole.29` | 限制旧回执写入 | [crates/oleafly-research/src/store/mod.rs · L695–713](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L695-L713) |
| `ole.30` | 任务成功后异步检查 | [crates/oleafly-research/src/scheduler.rs · L1726–1762](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L1726-L1762) |
| `ole.31` | 五项检查 | [crates/oleafly-research/src/evidence/mod.rs · L50–95](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/evidence/mod.rs#L50-L95) |
| `ole.32` | 写回、备份与回滚 | [src-tauri/src/research_tasks/apply.rs · L247–305](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/research_tasks/apply.rs#L247-L305) |
| `ole.33` | 接受与完成 | [crates/oleafly-research/src/store/mod.rs · L1548–1594](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L1548-L1594) |
| `ole.34` | 作业与任务分别记状态 | [crates/oleafly-research/src/model.rs · L381–389](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L381-L389) |
| `ole.35` | 独立计算的 Slurm 回执 | [crates/oleafly-research/src/runs/remote/slurm.rs · L160–192](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/remote/slurm.rs#L160-L192) |
| `ole.36` | 内部协议的方法名 | [src-tauri/src/agent_server/protocol.rs · L3–41](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent_server/protocol.rs#L3-L41) |
| `ole.37` | 隔离副本 | [crates/oleafly-research/src/isolation.rs · L125–174](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/isolation.rs#L125-L174) |
| `ole.38` | 任务提示与依赖摘要 | [crates/oleafly-research/src/prompt.rs · L6–40](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/prompt.rs#L6-L40) |
| `ole.39` | 助手恢复时的会话号检查 | [src-tauri/src/acp/runtime.rs · L1975–2010](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/acp/runtime.rs#L1975-L2010) |
| `ole.40` | 项目工具的另一方向 | [README.md · L199–203](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/README.md#L199-L203) |
| `ole.41` | 失败后续办或重开 | [crates/oleafly-research/src/store/mod.rs · L853–894](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L853-L894) |
| `ole.42` | 文献结果的合并标识 | [crates/oleafly-research/src/literature/merge.rs · L6–26](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/literature/merge.rs#L6-L26) |
| `ole.43` | 读取续办材料的上限 | [crates/oleafly-research/src/scheduler.rs · L35–43](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L35-L43) |
| `ole.44` | 续办读取的文件 | [crates/oleafly-research/src/scheduler.rs · L1339–1359](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L1339-L1359) |
| `ole.45` | 技能长度上限 | [src-tauri/src/agent/task_runtime.rs · L32–46](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent/task_runtime.rs#L32-L46) |
| `ole.46` | 技能过多时拒绝 | [src-tauri/src/agent/task_runtime.rs · L172–186](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/agent/task_runtime.rs#L172-L186) |
| `ole.47` | 返回作业记录末段 | [crates/oleafly-research/src/record.rs · L249–294](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/record.rs#L249-L294) |
| `ole.48` | 桌面并发初值 | [src-tauri/src/research_tasks/mod.rs · L37–46](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/src-tauri/src/research_tasks/mod.rs#L37-L46) |
| `ole.49` | 并发与等待池 | [crates/oleafly-research/src/scheduler.rs · L288–300](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/scheduler.rs#L288-L300) |
| `ole.50` | 按事件回传工具、作业和审批 | [crates/oleafly-research/src/model.rs · L803–848](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L803-L848) |
| `ole.51` | 任务输入与执行结果的字段 | [crates/oleafly-research/src/model.rs · L850–893](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/model.rs#L850-L893) |
| `oPkg` | 模块未发布，依赖四个本地包 | [crates/oleafly-research/Cargo.toml · L1–21](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/Cargo.toml#L1-L21) |
| `oA` | 修改版的网络使用条款 | [LICENSE · L540–549](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/LICENSE#L540-L549) |
| `oHost` | 宿主提供项目准入、计算、通知与费用等接口 | [crates/oleafly-research/src/host.rs · L123–166](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/host.rs#L123-L166) |
| `oCli` | 按项目判断是否桥接桌面 | [crates/oleafly-cli/src/commands/mcp_cmd.rs · L112–158](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/commands/mcp_cmd.rs#L112-L158) |
| `oRead` | 独立进程的读文件、搜索与题录工具 | [crates/oleafly-cli/src/mcp/tools.rs · L180–227](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/mcp/tools.rs#L180-L227) |
| `oCite` | 题录工具为只读且接触外部注册库 | [crates/oleafly-cli/src/mcp/tools.rs · L227–238](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/mcp/tools.rs#L227-L238) |
| `oCheck` | 投稿预检和源文件检查 | [crates/oleafly-cli/src/check/mcp.rs · L175–207](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/check/mcp.rs#L175-L207) |
| `oBuild` | 编译结果可能返回上次成功的 PDF | [crates/oleafly-cli/src/mcp/tools.rs · L356–373](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/mcp/tools.rs#L356-L373) |
| `oCheckCli` | 命令行预检参数及桌面端专有规则 | [docs/cli.md · L502–520](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L502-L520) |
| `oHead` | 无界面运行、候选目录与权限 | [docs/cli.md · L553–585](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L553-L585) |
| `oClean` | 普通任务按进程存活情况恢复 | [crates/oleafly-research/src/store/mod.rs · L1323–1366](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L1323-L1366) |
| `oRequeue` | 按隔离区和存续会话决定接续 | [crates/oleafly-research/src/store/mod.rs · L1850–1895](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L1850-L1895) |
| `oGenTest` | 领取、重派与取消竞态测试 | [crates/oleafly-research/src/store/tests.rs · L625–697](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/tests.rs#L625-L697) |
| `oConTest` | 两个后台执行者同时领取 | [crates/oleafly-research/src/store/tests.rs · L1597–1624](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/tests.rs#L1597-L1624) |
| `oKeepTest` | 离开应用后仍应继续的任务重新排队 | [crates/oleafly-research/src/store/tests.rs · L1710–1743](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/tests.rs#L1710-L1743) |
| `oFail` | 失败向已请求启动的排队后继传播 | [crates/oleafly-research/src/store/mod.rs · L2400–2444](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L2400-L2444) |
| `oClock` | 查询费用与耗尽条件 | [crates/oleafly-research/src/budget.rs · L101–125](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/budget.rs#L101-L125) |
| `oStart` | 返回本地运行记录后异步启动 | [crates/oleafly-research/src/runs/manager.rs · L241–260](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/manager.rs#L241-L260) |
| `oSave` | 持久化远端句柄与迟到时取消 | [crates/oleafly-research/src/runs/manager.rs · L383–425](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/manager.rs#L383-L425) |
| `oLost` | 缺少句柄和查询失败分别处理 | [crates/oleafly-research/src/runs/manager.rs · L750–797](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/manager.rs#L750-L797) |
| `oSbatch` | 在远端目录提交作业 | [crates/oleafly-research/src/runs/remote/slurm.rs · L160–174](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/remote/slurm.rs#L160-L174) |
| `oRemote` | 解析并保存集群作业号 | [crates/oleafly-research/src/runs/remote/slurm.rs · L506–524](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/remote/slurm.rs#L506-L524) |
| `oStatus` | 队列、记账与退出文件共同判断状态 | [crates/oleafly-research/src/runs/remote/slurm.rs · L296–338](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/remote/slurm.rs#L296-L338) |
| `oNoChange` | 无文件差异时完成任务 | [crates/oleafly-research/src/store/mod.rs · L1570–1597](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L1570-L1597) |
| `oQuery` | 待执行任务筛选查询 | [crates/oleafly-research/src/store/mod.rs · L370–397](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L370-L397) |
| `oClaim` | 更新领取状态与执行代次 | [crates/oleafly-research/src/store/mod.rs · L413–444](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/store/mod.rs#L413-L444) |
| `oNoReplay` | 解析作业号时取分号前的数字 | [crates/oleafly-research/src/runs/remote/slurm.rs · L176–193](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-research/src/runs/remote/slurm.rs#L176-L193) |
| `oStdio` | 命令行以标准输入输出提供独立 MCP 服务 | [docs/cli.md · L308–320](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L308-L320) |
| `oDir` | 指定其他项目目录 | [docs/cli.md · L51–57](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L51-L57) |
| `oExit` | 预检的退出码与定位单位 | [docs/cli.md · L522–525](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L522-L525) |
| `oHints` | 编译不是只读操作 | [crates/oleafly-cli/src/mcp/tools.rs · L166–182](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/src/mcp/tools.rs#L166-L182) |
| `oCliPkg` | 命令行包许可证、仓库内的二进制名与校对特性 | [crates/oleafly-cli/Cargo.toml · L1–18](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/crates/oleafly-cli/Cargo.toml#L1-L18) |
| `oCliWin` | 命令行在各系统的启用方法 | [docs/cli.md · L15–25](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L15-L25) |
| `oCliBin` | 仓库二进制目标名为 oleaflyc | [docs/cli.md · L947–948](https://github.com/Oleafly/Oleafly/blob/c115cc4a611ea075bf754fd1ad17075083fbc640/docs/cli.md#L947-L948) |

## Hapi

[tiann/hapi](https://github.com/tiann/hapi/tree/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a) · `1dbb7710da76686d917e7b3f7bc586cb4eb98b2a`

共 42 份文件，82 个位置。

| 定位编号 | 查证的分支 | 固定版本文件及行号 |
|---|---|---|
| `hapi.1` | 启动 Codex 服务 | [cli/src/codex/codexAppServerClient.ts · L253–282](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L253-L282) |
| `hapi.2` | 线程与回合控制 | [cli/src/codex/codexAppServerClient.ts · L396–468](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L396-L468) |
| `hapi.3` | 启动 agy acp | [cli/src/agy/utils/agyAcpBackend.ts · L9–29](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/agyAcpBackend.ts#L9-L29) |
| `hapi.4` | 按能力追加指令 | [cli/src/agy/agyAcpRemoteLauncher.ts · L913–962](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L913-L962) |
| `hapi.5` | 新建与续会话 | [cli/src/agy/agyAcpRemoteLauncher.ts · L1305–1349](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L1305-L1349) |
| `hapi.6` | 发送任务 | [cli/src/agy/agyAcpRemoteLauncher.ts · L1688–1710](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L1688-L1710) |
| `hapi.7` | 端点连接 | [cli/src/codex/shared/root.ts · L86–104](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/root.ts#L86-L104) |
| `hapi.8` | 命令与文件审批 | [cli/src/codex/utils/appServerPermissionAdapter.ts · L383–445](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L383-L445) |
| `hapi.9` | ACP 请求回调 | [cli/src/agent/backends/acp/AcpSdkBackend.ts · L324–348](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/backends/acp/AcpSdkBackend.ts#L324-L348) |
| `hapi.10` | 标题的模型接口 | [hub/src/sync/titleSuggestion.ts · L224–252](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/titleSuggestion.ts#L224-L252) |
| `hapi.11` | agy 的权限委托 | [cli/src/agy/agyAcpRemoteLauncher.ts · L1381–1406](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L1381-L1406) |
| `hapi.12` | 启动时的模型和权限 | [cli/src/codex/shared/launch.ts · L139–154](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/launch.ts#L139-L154) |
| `hapi.13` | 自管与附着实例的指令差异 | [cli/src/codex/shared/root.ts · L281–301](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/root.ts#L281-L301) |
| `hapi.14` | 线程参数构造方法 | [cli/src/codex/utils/appServerConfig.ts · L193–236](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerConfig.ts#L193-L236) |
| `hapi.15` | 按后端版本提供工具 | [cli/src/agy/utils/systemPrompt.ts · L13–45](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/utils/systemPrompt.ts#L13-L45) |
| `hapi.16` | 按工具身份核对自动审批 | [cli/src/agy/agyAcpRemoteLauncher.ts · L233–271](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L233-L271) |
| `hapi.17` | 给当前回合补充或另开回合 | [cli/src/codex/shared/root.ts · L227–249](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/root.ts#L227-L249) |
| `hapi.18` | 读取账户、额度与技能 | [cli/src/codex/codexAppServerClient.ts · L371–390](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L371-L390) |
| `hapi.19` | 查询 Codex 登录方式和额度 | [cli/src/agent/agentQuotas.ts · L539–593](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/agentQuotas.ts#L539-L593) |
| `hapi.20` | 单独查询 agy 用量与点数 | [cli/src/agent/agentQuotas.ts · L952–1005](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/agentQuotas.ts#L952-L1005) |
| `hapi.21` | 按目录合并技能与启用状态 | [cli/src/codex/shared/root.ts · L705–744](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/root.ts#L705-L744) |
| `hapi.22` | 检查旧版本与 ACP 启动失败 | [cli/src/agy/agyRemoteLauncher.ts · L5–15](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyRemoteLauncher.ts#L5-L15) |
| `hapi.23` | 版本不可读时使用旧路径 | [cli/src/agy/legacyStreamJson/agyVersion.ts · L69–89](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyVersion.ts#L69-L89) |
| `hapi.24` | 降级后撤掉追加指令标记 | [cli/src/agy/legacyStreamJson/index.ts · L17–43](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/index.ts#L17-L43) |
| `hapi.25` | 旧路径的流式输入输出 | [cli/src/agy/legacyStreamJson/agyHeadlessDriver.ts · L39–57](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyHeadlessDriver.ts#L39-L57) |
| `hapi.26` | 等待追加请求全部收尾 | [cli/src/agy/agyAcpRemoteLauncher.ts · L1715–1764](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L1715-L1764) |
| `hapi.27` | 实施前重查计划与消息队列 | [cli/src/codex/shared/root.ts · L675–702](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/root.ts#L675-L702) |
| `hapi.28` | 跨会话写操作的审批边界 | [cli/src/codex/utils/buildHapiMcpBridge.ts · L145–175](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/buildHapiMcpBridge.ts#L145-L175) |
| `hapi.29` | 子会话非空任务和父级来源 | [cli/src/modules/spawnPeer/spawnPeer.ts · L519–551](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L519-L551) |
| `hapi.30` | 校验目标引擎、模型和权限 | [cli/src/modules/spawnPeer/spawnPeer.ts · L609–659](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L609-L659) |
| `hapi.31` | 交付后查收，不确定时保留会话 | [cli/src/modules/spawnPeer/spawnPeer.ts · L728–788](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L728-L788) |
| `hapi.32` | 投递与运行中追加分两步 | [cli/src/modules/pingPeer/pingPeer.ts · L446–524](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/pingPeer/pingPeer.ts#L446-L524) |
| `hapi.33` | 只允许本会话更新的作业工具 | [cli/src/modules/sessionJob/sessionJobMcp.ts · L135–175](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/sessionJob/sessionJobMcp.ts#L135-L175) |
| `hapi.34` | 数据库领取唤醒请求 | [hub/src/store/sessionJobs.ts · L371–405](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/store/sessionJobs.ts#L371-L405) |
| `hapi.35` | 重启后的未送达唤醒 | [hub/src/sync/syncEngine.ts · L2622–2649](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/syncEngine.ts#L2622-L2649) |
| `hapi.36` | 唤醒时的忙碌例外 | [hub/src/sync/syncEngine.ts · L2718–2745](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/syncEngine.ts#L2718-L2745) |
| `hapi.37` | 唤醒前核对运行号 | [hub/src/sync/syncEngine.ts · L2799–2843](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/syncEngine.ts#L2799-L2843) |
| `hapi.38` | 回查任务文本的条件 | [cli/src/modules/spawnPeer/spawnPeer.ts · L480–503](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/modules/spawnPeer/spawnPeer.ts#L480-L503) |
| `hapi.39` | ACP 最低版本常量 | [cli/src/agy/legacyStreamJson/agyVersion.ts · L1–6](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyVersion.ts#L1-L6) |
| `hapi.40` | 会话后端的必选与可选方法 | [cli/src/agent/types.ts · L174–203](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/types.ts#L174-L203) |
| `hapi.41` | ACP 与工具调用记录 | [cli/src/agent/backends/acp/AcpSdkBackend.ts · L142–158](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/backends/acp/AcpSdkBackend.ts#L142-L158) |
| `hapi.42` | 共享 Codex 客户端接管回合事件 | [cli/src/codex/shared/root.ts · L94–112](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/root.ts#L94-L112) |
| `hapi.43` | 按会话和本次调用区分标识 | [cli/src/agent/backends/acp/toolCallLifetimes.ts · L91–153](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/backends/acp/toolCallLifetimes.ts#L91-L153) |
| `hPkg` | CLI 分发方式与许可证 | [cli/package.json · L1–21](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/package.json#L1-L21) |
| `hA` | AGPL 网络交互条款 | [cli/LICENSE · L540–549](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/LICENSE#L540-L549) |
| `hWeb` | Hub 的会话、消息、审批、机器和事件路由 | [hub/src/web/server.ts · L491–502](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/server.ts#L491-L502) |
| `hAuth` | 鉴别身份并设置命名空间 | [hub/src/web/middleware/auth.ts · L32–53](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/middleware/auth.ts#L32-L53) |
| `hSpawn` | 创建会话的入口不接受任务正文 | [hub/src/web/routes/machines.ts · L223–256](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/machines.ts#L223-L256) |
| `hSpawn2` | 执行器、目录、模型、权限和会话分组 | [hub/src/web/routes/machines.ts · L299–352](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/machines.ts#L299-L352) |
| `hMessage` | 投递消息和本地编号 | [hub/src/web/routes/messages.ts · L135–167](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/messages.ts#L135-L167) |
| `hPage` | 按时间和序号翻阅消息 | [hub/src/web/routes/messages.ts · L10–42](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/messages.ts#L10-L42) |
| `hApprove` | 审批请求须仍然存在 | [hub/src/web/routes/permissions.ts · L33–79](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/permissions.ts#L33-L79) |
| `hStream` | 恢复事件流的游标来源 | [hub/src/web/routes/events.ts · L50–63](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/events.ts#L50-L63) |
| `hReplay` | 先告知是否能补发再推送后续事件 | [hub/src/web/routes/events.ts · L87–136](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/events.ts#L87-L136) |
| `hRing` | 有大小限制的事件缓冲 | [hub/src/sse/sseManager.ts · L29–60](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sse/sseManager.ts#L29-L60) |
| `hGap` | 进程、命名空间与丢失区间检查 | [hub/src/sse/sseManager.ts · L166–211](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sse/sseManager.ts#L166-L211) |
| `hSteer` | 追加输入时区分发出与被接受 | [cli/src/codex/codexAppServerClient.ts · L479–495](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L479-L495) |
| `hEndpoint` | 共享端点只应答自己负责的请求 | [cli/src/codex/codexAppServerClient.ts · L794–815](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L794-L815) |
| `hSlash` | 先写未知再执行有副作用的命令 | [cli/src/codex/shared/queue.ts · L183–202](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/queue.ts#L183-L202) |
| `hIndet` | 回执乱序、重放、取消与定向追加的测试 | [cli/src/codex/shared/queue.test.ts · L98–128](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/shared/queue.test.ts#L98-L128) |
| `hPrompt` | 追加消息送出、答复及尾部事件排空 | [cli/src/agent/backends/acp/AcpSdkBackend.ts · L1090–1156](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/backends/acp/AcpSdkBackend.ts#L1090-L1156) |
| `hStop` | 取消对话时处理未答复的表单 | [cli/src/agent/backends/acp/AcpSdkBackend.ts · L1046–1056](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agent/backends/acp/AcpSdkBackend.ts#L1046-L1056) |
| `hAgyAck` | 追加后应答不确定时保留待核实状态 | [cli/src/agy/agyAcpRemoteLauncher.ts · L2229–2249](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L2229-L2249) |
| `hAgyNew` | 请求恢复与新建时清理旧状态 | [cli/src/agy/agyAcpRemoteLauncher.ts · L1307–1358](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/agyAcpRemoteLauncher.ts#L1307-L1358) |
| `hProtocol` | 命令、文件和额外权限分别处理 | [cli/src/codex/utils/appServerPermissionAdapter.ts · L395–449](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L395-L449) |
| `hCodexDeps` | 客户端依赖仓库内部工具与类型 | [cli/src/codex/codexAppServerClient.ts · L1–24](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/codexAppServerClient.ts#L1-L24) |
| `hVer` | 读取版本后决定是否使用流式命令行 | [cli/src/agy/legacyStreamJson/agyVersion.ts · L52–90](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/agy/legacyStreamJson/agyVersion.ts#L52-L90) |
| `hGrants` | 单次与会话授权以及拒绝的返回值 | [cli/src/codex/utils/appServerPermissionAdapter.ts · L58–92](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/cli/src/codex/utils/appServerPermissionAdapter.ts#L58-L92) |
| `hQState` | 按本地编号查询投递状态 | [hub/src/web/routes/messages.ts · L110–133](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/messages.ts#L110-L133) |
| `hQRows` | 投递、待查和已调用的分类依据 | [hub/src/sync/messageService.ts · L312–327](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L312-L327) |
| `hSwept` | 会话关闭时补写时间和事件，明确标记未送达 | [hub/src/sync/messageService.ts · L1149–1198](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L1149-L1198) |
| `hInvoked` | 单独保存真正送达执行端的标记 | [hub/src/store/messages.ts · L1810–1834](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/store/messages.ts#L1810-L1834) |
| `hView` | 消息视图的字段范围 | [hub/src/sync/messageService.ts · L92–108](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L92-L108) |
| `hTrans` | 启用翻译时可能改变发送正文 | [hub/src/sync/messageService.ts · L976–1007](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/messageService.ts#L976-L1007) |
| `hReceipt` | 注册跨会话回复，检查父子归属与原始消息 | [hub/src/web/routes/sessionReceipts.ts · L8–43](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/web/routes/sessionReceipts.ts#L8-L43) |
| `hPosition` | 按消费时刻和序号定位，排除回显 | [hub/src/sync/sessionReceiptService.ts · L147–185](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/sessionReceiptService.ts#L147-L185) |
| `hSweep` | Hub 重启后查父会话再决定是否补投 | [hub/src/sync/sessionReceiptService.ts · L350–378](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/sessionReceiptService.ts#L350-L378) |
| `hFollow` | 发现更新的收尾答复时可以补投 | [hub/src/sync/sessionReceiptService.ts · L392–410](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/sessionReceiptService.ts#L392-L410) |
| `hJobPre` | 作业终态唤醒消息的标记 | [hub/src/sync/sessionJobWake.ts · L25–31](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/src/sync/sessionJobWake.ts#L25-L31) |
| `hRP` | 单独识别跨会话回复 | [shared/src/sessionReceipts.ts · L62–64](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/shared/src/sessionReceipts.ts#L62-L64) |
| `hHubPkg` | Hub 声明 AGPL 3.0 only | [hub/package.json · L1–9](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/hub/package.json#L1-L9) |
| `hWebPkg` | 网页客户端声明 AGPL 3.0 only | [web/package.json · L1–9](https://github.com/tiann/hapi/blob/1dbb7710da76686d917e7b3f7bc586cb4eb98b2a/web/package.json#L1-L9) |

## DeerFlow

[bytedance/deer-flow](https://github.com/bytedance/deer-flow/tree/3dcc0ba7fc70d5013f823105c107b1288e794bc4) · `3dcc0ba7fc70d5013f823105c107b1288e794bc4`

共 55 份文件，107 个位置。

| 定位编号 | 查证的分支 | 固定版本文件及行号 |
|---|---|---|
| `deer.1` | 评审技能 | [skills/public/academic-paper-review/SKILL.md · L36–145](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/skills/public/academic-paper-review/SKILL.md#L36-L145) |
| `deer.2` | 主智能体并发限制 | [backend/packages/harness/deerflow/agents/lead_agent/agent.py · L760–781](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L760-L781) |
| `deer.3` | 批次交接和验收 | [backend/packages/harness/deerflow/subagents/batch_service.py · L1253–1280](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/batch_service.py#L1253-L1280) |
| `deer.4` | 创建模型和主图 | [backend/packages/harness/deerflow/agents/lead_agent/agent.py · L1490–1515](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L1490-L1515) |
| `deer.5` | Responses 的请求 | [backend/packages/harness/deerflow/models/openai_codex_provider.py · L396–426](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/models/openai_codex_provider.py#L396-L426) |
| `deer.6` | 通用 ACP 请求 | [backend/packages/harness/deerflow/tools/builtins/invoke_acp_agent_tool.py · L336–400](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/builtins/invoke_acp_agent_tool.py#L336-L400) |
| `deer.7` | Codex 的 ACP 配置示例 | [config.example.yaml · L2472–2481](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/config.example.yaml#L2472-L2481) |
| `deer.8` | 组装持久上下文与记忆 | [backend/packages/harness/deerflow/agents/lead_agent/agent.py · L628–695](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L628-L695) |
| `deer.9` | 压缩保留项 | [backend/packages/harness/deerflow/agents/middlewares/durable_context_middleware.py · L1–22](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/durable_context_middleware.py#L1-L22) |
| `deer.10` | 工具延迟展示 | [backend/packages/harness/deerflow/agents/lead_agent/agent.py · L716–731](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L716-L731) |
| `deer.11` | 子任务工具过滤 | [backend/packages/harness/deerflow/subagents/executor.py · L964–985](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L964-L985) |
| `deer.12` | 人工工具审批 | [backend/packages/harness/deerflow/agents/lead_agent/agent.py · L917–943](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L917-L943) |
| `deer.13` | Mem0 自动写入与注入 | [backend/packages/harness/deerflow/agents/memory/backends/mem0/mem0_manager.py · L185–251](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/memory/backends/mem0/mem0_manager.py#L185-L251) |
| `deer.14` | OpenViking 读取范围 | [backend/packages/harness/deerflow/agents/memory/backends/openviking/openviking_manager.py · L249–285](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/memory/backends/openviking/openviking_manager.py#L249-L285) |
| `deer.15` | 检查不可用时保留结果 | [backend/packages/harness/deerflow/subagents/batch_service.py · L1262–1291](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/batch_service.py#L1262-L1291) |
| `deer.16` | 主图的最终装配 | [backend/packages/harness/deerflow/agents/lead_agent/agent.py · L1600–1627](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L1600-L1627) |
| `deer.17` | 按可见范围编排技能目录 | [backend/packages/harness/deerflow/agents/lead_agent/prompt.py · L894–911](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/prompt.py#L894-L911) |
| `deer.18` | 显式技能激活与工具声明 | [backend/packages/harness/deerflow/agents/lead_agent/prompt.py · L929–939](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/prompt.py#L929-L939) |
| `deer.19` | 子智能体的角色提示 | [backend/packages/harness/deerflow/subagents/executor.py · L1156–1196](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L1156-L1196) |
| `deer.20` | Mem0 主动查询 | [backend/packages/harness/deerflow/agents/memory/backends/mem0/mem0_manager.py · L311–340](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/memory/backends/mem0/mem0_manager.py#L311-L340) |
| `deer.21` | OpenViking 主动查询 | [backend/packages/harness/deerflow/agents/memory/backends/openviking/openviking_manager.py · L317–347](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/memory/backends/openviking/openviking_manager.py#L317-L347) |
| `deer.22` | 托管角色的配置与默认值 | [backend/packages/harness/deerflow/persistence/managed_subagents/base.py · L13–45](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/managed_subagents/base.py#L13-L45) |
| `deer.23` | 强制排除三项工具 | [backend/packages/harness/deerflow/persistence/managed_subagents/base.py · L68–86](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/managed_subagents/base.py#L68-L86) |
| `deer.24` | 角色查看权限与管理员创建 | [backend/app/gateway/routers/subagents.py · L157–204](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/subagents.py#L157-L204) |
| `deer.25` | 更新后重新验证与删除权限 | [backend/app/gateway/routers/subagents.py · L207–250](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/subagents.py#L207-L250) |
| `deer.26` | 同名优先级与时限 | [backend/packages/harness/deerflow/subagents/registry.py · L130–171](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/registry.py#L130-L171) |
| `deer.27` | 技能、模型和推理设置覆盖 | [backend/packages/harness/deerflow/subagents/registry.py · L172–199](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/registry.py#L172-L199) |
| `deer.28` | 用当前运行号计算余量 | [backend/packages/harness/deerflow/agents/middlewares/subagent_limit_middleware.py · L133–177](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/subagent_limit_middleware.py#L133-L177) |
| `deer.29` | 系统约定与验收条件分开 | [backend/packages/harness/deerflow/subagents/executor.py · L1760–1786](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L1760-L1786) |
| `deer.30` | 技能、延迟工具与最终系统消息 | [backend/packages/harness/deerflow/subagents/executor.py · L1787–1828](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L1787-L1828) |
| `deer.31` | 将父级用户与角色传入委派 | [backend/packages/harness/deerflow/subagents/executor.py · L2099–2119](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/subagents/executor.py#L2099-L2119) |
| `deer.32` | 组装提示前后的固定文字 | [backend/packages/harness/deerflow/config/prompt_overlay.py · L1–13](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/config/prompt_overlay.py#L1-L13) |
| `deer.33` | 技能更新及审查的默认开关 | [backend/packages/harness/deerflow/config/skill_evolution_config.py · L4–18](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/config/skill_evolution_config.py#L4-L18) |
| `deer.34` | 按配置装载技能修改与调度工具 | [backend/packages/harness/deerflow/tools/tools.py · L253–276](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/tools.py#L253-L276) |
| `deer.35` | 技能改进的触发规程 | [backend/packages/harness/deerflow/agents/lead_agent/prompt.py · L419–444](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/lead_agent/prompt.py#L419-L444) |
| `deer.36` | 补丁校验与并发修改拦截 | [backend/packages/harness/deerflow/tools/skill_manage_tool.py · L305–332](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/skill_manage_tool.py#L305-L332) |
| `deer.37` | 扩展修改服务的注册条件 | [backend/packages/harness/deerflow/extensions/host_capabilities.py · L104–119](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/extensions/host_capabilities.py#L104-L119) |
| `deer.38` | 绑定来源与基准版本的提案 | [backend/packages/harness/deerflow/skills/mutations/service.py · L172–216](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/skills/mutations/service.py#L172-L216) |
| `deer.39` | 提交前再查版本和审查结果 | [backend/packages/harness/deerflow/skills/mutations/service.py · L467–514](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/skills/mutations/service.py#L467-L514) |
| `deer.40` | 退回前核对现行版本与有效期 | [backend/packages/harness/deerflow/skills/mutations/service.py · L543–607](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/skills/mutations/service.py#L543-L607) |
| `deer.41` | 按时区计算下次时间 | [backend/packages/harness/deerflow/scheduler/schedules.py · L77–131](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/scheduler/schedules.py#L77-L131) |
| `deer.42` | 到期任务排重和租约领取 | [backend/packages/harness/deerflow/persistence/scheduled_tasks/sql.py · L492–554](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/scheduled_tasks/sql.py#L492-L554) |
| `deer.43` | 按尝试号启动并带上常驻要求 | [backend/app/scheduler/service.py · L831–876](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/scheduler/service.py#L831-L876) |
| `deer.44` | 连续未达成的统计口径 | [backend/packages/harness/deerflow/persistence/scheduled_task_runs/finalization.py · L48–109](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/scheduled_task_runs/finalization.py#L48-L109) |
| `deer.45` | 结束回执与目标未达成 | [backend/packages/harness/deerflow/persistence/scheduled_task_runs/finalization.py · L124–177](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/scheduled_task_runs/finalization.py#L124-L177) |
| `deer.46` | 结束、主动停止与自动暂停 | [backend/packages/harness/deerflow/persistence/scheduled_task_runs/finalization.py · L179–210](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/scheduled_task_runs/finalization.py#L179-L210) |
| `deer.47` | 改动目标后的计数界限 | [backend/packages/harness/deerflow/persistence/scheduled_tasks/sql.py · L429–477](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/scheduled_tasks/sql.py#L429-L477) |
| `deer.48` | 添加常驻备注时重设界限 | [backend/packages/harness/deerflow/persistence/scheduled_tasks/sql.py · L884–903](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/persistence/scheduled_tasks/sql.py#L884-L903) |
| `deer.49` | 合并工具和同名优先级 | [backend/packages/harness/deerflow/tools/tools.py · L416–451](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/tools.py#L416-L451) |
| `deer.50` | 个人 MCP 连接每次调用重核归属 | [backend/packages/harness/deerflow/mcp/user_tools.py · L34–77](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/mcp/user_tools.py#L34-L77) |
| `deer.51` | 生成当前工具目录指纹 | [backend/packages/harness/deerflow/tools/builtins/tool_search.py · L113–126](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/builtins/tool_search.py#L113-L126) |
| `deer.52` | 按需取参数结构及记录名称 | [backend/packages/harness/deerflow/tools/builtins/tool_search.py · L239–275](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/builtins/tool_search.py#L239-L275) |
| `deer.53` | 只从已选工具组装延迟目录 | [backend/packages/harness/deerflow/tools/builtins/tool_search.py · L280–322](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/builtins/tool_search.py#L280-L322) |
| `deer.54` | 目录或用户回合变化后重新检查 | [backend/packages/harness/deerflow/agents/middlewares/deferred_tool_filter_middleware.py · L52–88](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/deferred_tool_filter_middleware.py#L52-L88) |
| `deer.55` | 过滤未发现工具并拦截直接调用 | [backend/packages/harness/deerflow/agents/middlewares/deferred_tool_filter_middleware.py · L90–116](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/deferred_tool_filter_middleware.py#L90-L116) |
| `deer.56` | 技能目录的名称和意图检索 | [backend/packages/harness/deerflow/skills/catalog.py · L145–177](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/skills/catalog.py#L145-L177) |
| `deer.57` | 用户点名技能时再次检查范围 | [backend/packages/harness/deerflow/agents/middlewares/skill_activation_middleware.py · L330–379](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/skill_activation_middleware.py#L330-L379) |
| `deer.58` | 按本轮读取记录识别已用技能 | [backend/packages/harness/deerflow/agents/middlewares/skill_context.py · L143–207](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/skill_context.py#L143-L207) |
| `deer.59` | 压缩后只保留技能引用 | [backend/packages/harness/deerflow/agents/middlewares/skill_context.py · L211–237](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/skill_context.py#L211-L237) |
| `deer.60` | 本地工具产物的跨角色限制 | [backend/packages/harness/deerflow/tools/artifact_registry.py · L605–644](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/artifact_registry.py#L605-L644) |
| `deer.61` | 后台 MCP 任务的默认配置 | [backend/packages/harness/deerflow/config/mcp_tasks_config.py · L4–15](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/config/mcp_tasks_config.py#L4-L15) |
| `deer.62` | 任务工具组和持久化前提 | [backend/packages/harness/deerflow/mcp/tasks/runtime.py · L123–144](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/mcp/tasks/runtime.py#L123-L144) |
| `deer.63` | 启动网关时登记驱动和服务 | [backend/app/gateway/app.py · L966–1001](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/app.py#L966-L1001) |
| `deer.64` | 发现工具后包入任务与审批配置 | [backend/packages/harness/deerflow/mcp/tools.py · L1404–1425](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/mcp/tools.py#L1404-L1425) |
| `deer.65` | 检查三个工具并隐藏原始控制接口 | [backend/packages/harness/deerflow/mcp/tools.py · L1056–1117](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/mcp/tools.py#L1056-L1117) |
| `deer.66` | 记录归属与包装提交工具 | [backend/packages/harness/deerflow/mcp/tools.py · L998–1053](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/mcp/tools.py#L998-L1053) |
| `deer.67` | 调用远端提交工具并取得任务号 | [backend/packages/harness/deerflow/mcp/tasks/ordinary.py · L217–270](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/mcp/tasks/ordinary.py#L217-L270) |
| `deer.68` | 保存远端标识及调用记录 | [backend/app/mcp_tasks/service.py · L323–380](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/mcp_tasks/service.py#L323-L380) |
| `deer.69` | 落库异常时请求取消的例外 | [backend/app/mcp_tasks/service.py · L381–430](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/mcp_tasks/service.py#L381-L430) |
| `deer.70` | 定时处理取消、领取、轮询和通知 | [backend/app/mcp_tasks/service.py · L819–855](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/mcp_tasks/service.py#L819-L855) |
| `deer.71` | 按当前用户与线程取消 | [backend/packages/harness/deerflow/tools/builtins/background_tasks_tool.py · L63–92](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/builtins/background_tasks_tool.py#L63-L92) |
| `deer.72` | 结果过大时改存预览 | [backend/app/mcp_tasks/service.py · L1645–1677](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/mcp_tasks/service.py#L1645-L1677) |
| `deer.73` | ACP 工具的超时和文本返回 | [backend/packages/harness/deerflow/tools/builtins/invoke_acp_agent_tool.py · L389–422](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/tools/builtins/invoke_acp_agent_tool.py#L389-L422) |
| `dLic` | 项目根目录 MIT 许可 | [LICENSE · L1–13](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/LICENSE#L1-L13) |
| `dPkg` | Python 版本和核心依赖 | [backend/packages/harness/pyproject.toml · L1–36](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/pyproject.toml#L1-L36) |
| `dPublic` | 公开导出的工厂与功能选项 | [backend/packages/harness/deerflow/agents/__init__.py · L3–39](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/__init__.py#L3-L39) |
| `dMake` | 直接按参数装配智能体 | [backend/packages/harness/deerflow/agents/factory.py · L73–111](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L73-L111) |
| `dImpl` | 校验检查点、组装中间件与工具去重 | [backend/packages/harness/deerflow/agents/factory.py · L146–203](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L146-L203) |
| `dFeatures` | 子代理、记忆与摘要等功能的默认开关 | [backend/packages/harness/deerflow/agents/features.py · L17–41](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/features.py#L17-L41) |
| `dDurable` | 在压缩前登记委派并合并系统消息 | [backend/packages/harness/deerflow/agents/factory.py · L277–306](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L277-L306) |
| `dSubRuntime` | 显式传入子任务运行时和批处理提交器 | [backend/packages/harness/deerflow/agents/factory.py · L377–423](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L377-L423) |
| `dClarify` | 按功能装配时追加澄清工具 | [backend/packages/harness/deerflow/agents/factory.py · L456–475](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L456-L475) |
| `dClient` | 内嵌客户端的线程说明与配置 | [backend/packages/harness/deerflow/client.py · L217–264](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/client.py#L217-L264) |
| `dCache` | 客户端缓存键纳入调用者和工具范围 | [backend/packages/harness/deerflow/client.py · L394–448](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/client.py#L394-L448) |
| `dClientTool` | 个人技能与工具分组 | [backend/packages/harness/deerflow/client.py · L490–552](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/client.py#L490-L552) |
| `dCP` | 缺省检查点和不完整的 MCP 目录 | [backend/packages/harness/deerflow/client.py · L637–653](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/client.py#L637-L653) |
| `dCPS` | 缺省为进程内存，显式配置持久化 | [backend/packages/harness/deerflow/runtime/checkpointer/provider.py · L198–218](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/runtime/checkpointer/provider.py#L198-L218) |
| `dClientRules` | 组和插件的空列表语义 | [docs/guide/api-and-client.md · L105–115](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/docs/guide/api-and-client.md#L105-L115) |
| `dThreads` | 为指定线程建立元数据和初始检查点 | [backend/app/gateway/routers/threads.py · L1115–1138](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/threads.py#L1115-L1138) |
| `dAdmission` | 后台创建运行与请求幂等键 | [backend/app/gateway/routers/thread_runs.py · L1382–1397](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L1382-L1397) |
| `dScope` | 公开请求与内部请求的键作用域不同 | [backend/app/gateway/routers/thread_runs.py · L188–220](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L188-L220) |
| `dRunSpec` | 断流默认值、回调占位与并发策略 | [backend/app/gateway/run_models.py · L29–56](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/run_models.py#L29-L56) |
| `dReuse` | 同键重复需核对输入、角色与对话引用 | [backend/app/gateway/services.py · L3473–3512](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/services.py#L3473-L3512) |
| `dReuseTest` | 相同请求重试复用已有运行的测试 | [backend/tests/test_thread_run_idempotency.py · L62–76](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/tests/test_thread_run_idempotency.py#L62-L76) |
| `dRunQ` | 依据线程号与运行号读取并取消 | [backend/app/gateway/routers/thread_runs.py · L1653–1677](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L1653-L1677) |
| `dEvents` | 按序补取已留存的运行事件 | [backend/app/gateway/routers/thread_runs.py · L2237–2256](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L2237-L2256) |
| `dAnswers` | 按运行号分页取消息 | [backend/app/gateway/routers/runs.py · L97–124](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/runs.py#L97-L124) |
| `dGatewayApprove` | 列出工具请求、按运行号答复与撤销授权 | [backend/app/gateway/routers/thread_runs.py · L108–126](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/routers/thread_runs.py#L108-L126) |
| `dCancel` | 取消受理、完成确认与回退失败 | [docs/guide/api-and-client.md · L11–37](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/docs/guide/api-and-client.md#L11-L37) |
| `dId` | 恢复型请求对恢复内容另存指纹 | [backend/app/gateway/services.py · L1176–1191](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/services.py#L1176-L1191) |
| `dMixed` | 澄清会阻止同批的其他工具 | [backend/packages/harness/deerflow/agents/middlewares/clarification_middleware.py · L75–95](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/middlewares/clarification_middleware.py#L75-L95) |
| `dMixedTest` | 同批工具不执行的上游回归用例 | [backend/tests/test_clarification_drop_siblings_graph_integration.py · L122–154](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/tests/test_clarification_drop_siblings_graph_integration.py#L122-L154) |
| `dChain` | 沙箱延迟装载与自定义护栏实例 | [backend/packages/harness/deerflow/agents/factory.py · L250–275](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L250-L275) |
| `dLoop` | 循环检测与令牌预算的装配 | [backend/packages/harness/deerflow/agents/factory.py · L425–444](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L425-L444) |
| `dMTools` | 主动记忆工具与被动写入的关系 | [backend/packages/harness/deerflow/agents/factory.py · L321–361](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/agents/factory.py#L321-L361) |
| `dReset` | 客户端装载应用配置，技能更新可要求重建智能体 | [backend/packages/harness/deerflow/client.py · L287–333](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/packages/harness/deerflow/client.py#L287-L333) |
| `dMount` | 注册网关运行路由 | [backend/app/gateway/app.py · L1519–1525](https://github.com/bytedance/deer-flow/blob/3dcc0ba7fc70d5013f823105c107b1288e794bc4/backend/app/gateway/app.py#L1519-L1525) |

## ARIS

[wanshuiyin/Auto-claude-code-research-in-sleep](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/tree/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49) · `d2d74840ad3f5937f4c7b0a16492a1438b5d6a49`

共 17 份文件，52 个位置。

| 定位编号 | 查证的分支 | 固定版本文件及行号 |
|---|---|---|
| `aris.1` | 自动评审上限和日志 | [skills/auto-review-loop/SKILL.md · L19–35](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/auto-review-loop/SKILL.md#L19-L35) |
| `aris.2` | 压缩后恢复 | [skills/auto-review-loop/SKILL.md · L252–275](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/auto-review-loop/SKILL.md#L252-L275) |
| `aris.3` | 执行与评审权限 | [tools/run_state.py · L212–289](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L212-L289) |
| `aris.4` | 实验监测与结果文件 | [skills/monitor-experiment/SKILL.md · L21–66](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/monitor-experiment/SKILL.md#L21-L66) |
| `aris.5` | Codex 命令行桥 | [mcp-servers/codex-exec/server.py · L141–169](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/codex-exec/server.py#L141-L169) |
| `aris.6` | agy 命令行桥 | [mcp-servers/antigravity-exec/server.py · L152–184](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/antigravity-exec/server.py#L152-L184) |
| `aris.7` | 图像专用调试入口 | [mcp-servers/codex-image2/server.py · L461–481](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/codex-image2/server.py#L461-L481) |
| `aris.8` | 评审者的选择和路由 | [tools/reviewer_route.py · L62–124](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L62-L124) |
| `aris.9` | 续接时恢复配置 | [mcp-servers/codex-exec/server.py · L379–417](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/codex-exec/server.py#L379-L417) |
| `aris.10` | agy 续接及返回 | [mcp-servers/antigravity-exec/server.py · L494–554](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/antigravity-exec/server.py#L494-L554) |
| `aris.11` | 兼容模型服务 | [mcp-servers/llm-chat/server.py · L170–204](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L170-L204) |
| `aris.12` | 选题关口再查评审来源 | [tools/idea_discovery_gate.py · L80–116](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/idea_discovery_gate.py#L80-L116) |
| `aris.13` | 评审后端名单与工具对 | [tools/reviewer_route.py · L12–33](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L12-L33) |
| `aris.14` | 新建、续接与改换后端 | [skills/auto-review-loop/SKILL.md · L44–69](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/auto-review-loop/SKILL.md#L44-L69) |
| `aris.15` | 只在外部等待处安排定时 | [skills/auto-review-loop/SKILL.md · L10–17](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/auto-review-loop/SKILL.md#L10-L17) |
| `aris.16` | 可选模型接口的切换前提 | [skills/shared-references/reviewer-routing.md · L66–100](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/shared-references/reviewer-routing.md#L66-L100) |
| `aris.17` | 文件外发与评审后端记录 | [skills/shared-references/reviewer-routing.md · L115–150](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/shared-references/reviewer-routing.md#L115-L150) |
| `aris.18` | 评审工具默认值 | [mcp-servers/llm-chat/server.py · L61–65](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L61-L65) |
| `aris.19` | 列出可用工具时检查开关 | [mcp-servers/llm-chat/server.py · L584–611](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L584-L611) |
| `aris.20` | 实际调用时复查开关 | [mcp-servers/llm-chat/server.py · L650–666](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L650-L666) |
| `aris.21` | 正式 HTTP 复核只尝试一次 | [mcp-servers/llm-chat/server.py · L250–308](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L250-L308) |
| `aris.22` | 复核文件内容与系统消息 | [mcp-servers/llm-chat/server.py · L380–411](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L380-L411) |
| `aris.23` | 区分已知模型家族 | [mcp-servers/llm-chat/server.py · L329–359](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L329-L359) |
| `aris.24` | 首次复核与返回的身份字段 | [mcp-servers/llm-chat/server.py · L413–459](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L413-L459) |
| `aris.25` | 续评所用历史和模型约束 | [mcp-servers/llm-chat/server.py · L461–509](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L461-L509) |
| `aris.26` | 进程内的评审记录 | [mcp-servers/llm-chat/server.py · L90–93](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/mcp-servers/llm-chat/server.py#L90-L93) |
| `aLic` | 项目根目录 MIT 许可 | [LICENSE · L1–12](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/LICENSE#L1-L12) |
| `aRoute` | 选择优先级、配置继承与原生委派 | [tools/reviewer_route.py · L65–103](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L65-L103) |
| `aTools` | 返回的工具名和命令行参数 | [tools/reviewer_route.py · L114–146](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/reviewer_route.py#L114-L146) |
| `aGate` | 完成范围、同族暂定与跨族接受 | [tools/review_gate.py · L334–373](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L334-L373) |
| `aStop` | 普通 Codex 正向评价可停止循环 | [tools/review_gate.py · L417–424](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L417-L424) |
| `aNoCopy` | 申报身份与实际返回模型的要求 | [tools/review_gate.py · L156–168](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L156-L168) |
| `aAdvance` | 暂定状态可否推进由运行策略指定 | [tools/run_state.py · L61–76](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L61-L76) |
| `aWriter` | 阶段文件的单写入者假设 | [tools/run_state.py · L34–38](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L34-L38) |
| `aLock` | 文件锁、临时文件与替换 | [tools/run_state.py · L91–135](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L91-L135) |
| `aResume` | 未验收的完成项仍要恢复 | [tools/run_state.py · L330–341](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L330-L341) |
| `aAccept` | 记录裁决标识和核对模型家族 | [tools/run_state.py · L229–274](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/run_state.py#L229-L274) |
| `aStall` | 没有新发现时累计并返回方向建议 | [tools/iteration_log.py · L95–119](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/iteration_log.py#L95-L119) |
| `aCount` | 结构调整和请求人工的触发次数 | [tools/iteration_log.py · L42–44](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/iteration_log.py#L42-L44) |
| `aEvidence` | 按路径或通配符定位数值并报告状态 | [tools/evidence_check.py · L130–164](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/evidence_check.py#L130-L164) |
| `aEvidenceBatch` | 多条数据预检及命令行入口 | [tools/evidence_check.py · L167–207](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/evidence_check.py#L167-L207) |
| `aClaim` | 证据预检脚本可以警告后跳过 | [skills/result-to-claim/SKILL.md · L66–107](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/result-to-claim/SKILL.md#L66-L107) |
| `aMeta` | 由人指定修改候选后再审 | [skills/meta-apply/SKILL.md · L21–54](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/meta-apply/SKILL.md#L21-L54) |
| `aMetaLand` | 授权写入前重审单个补丁 | [skills/meta-apply/SKILL.md · L80–110](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/meta-apply/SKILL.md#L80-L110) |
| `aQueue` | 阶段依赖与包含受阻作业的结束条件 | [skills/experiment-queue/scripts/queue_manager.py · L211–229](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L211-L229) |
| `aOutput` | 先检查文件再看异常或进程 | [skills/experiment-queue/scripts/queue_manager.py · L284–310](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L284-L310) |
| `aActive` | 选择可以启动的后继任务 | [skills/experiment-queue/scripts/queue_manager.py · L313–322](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L313-L322) |
| `aOOM` | 清理和内存不足重试 | [skills/experiment-queue/scripts/queue_manager.py · L337–373](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L337-L373) |
| `aStuck` | 阶段结束与队列停止的写入条件 | [skills/experiment-queue/scripts/queue_manager.py · L400–412](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L400-L412) |
| `aThreshold` | 数值与文字裁决同时达标 | [tools/review_gate.py · L188–210](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L188-L210) |
| `aClass` | 默认裁决及可信度字段 | [tools/review_gate.py · L35–44](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/tools/review_gate.py#L35-L44) |
| `aQglob` | 输出文件按通配符是否命中判断 | [skills/experiment-queue/scripts/queue_manager.py · L163–168](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep/blob/d2d74840ad3f5937f4c7b0a16492a1438b5d6a49/skills/experiment-queue/scripts/queue_manager.py#L163-L168) |

## 见地

[CaoGongce02/insight-research-skills](https://github.com/CaoGongce02/insight-research-skills/tree/17feca2813e65fa6da6639da631d9b5f37989d32) · `17feca2813e65fa6da6639da631d9b5f37989d32`

共 16 份文件，29 个位置。

| 定位编号 | 查证的分支 | 固定版本文件及行号 |
|---|---|---|
| `ins.1` | 七项技能的适用时机 | [README.md · L37–47](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/README.md#L37-L47) |
| `ins.2` | 阶段与关键判断 | [templates/项目页.md · L5–43](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L5-L43) |
| `ins.3` | 单次比较的停止位置 | [skills/story-and-experiments/SKILL.md · L6–12](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/story-and-experiments/SKILL.md#L6-L12) |
| `ins.4` | 模拟审稿如何变成实验 | [skills/mock-review/SKILL.md · L22–37](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/SKILL.md#L22-L37) |
| `ins.5` | 数字匹配的局限 | [skills/paper-writing/scripts/number_trace.py · L2–15](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L2-L15) |
| `ins.6` | 宿主安装位置 | [install.py · L1–25](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/install.py#L1-L25) |
| `ins.7` | 参谋与读者的职责边界 | [skills/advisors-and-readers/SKILL.md · L22–36](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/advisors-and-readers/SKILL.md#L22-L36) |
| `ins.8` | 检索失败重试与按来源去重 | [skills/research-exploration/scripts/prior_search.py · L99–120](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L99-L120) |
| `ins.9` | 获准联网后分来源检索 | [skills/research-exploration/scripts/prior_search.py · L123–161](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L123-L161) |
| `ins.10` | 另存失败清单及退出条件 | [skills/research-exploration/scripts/prior_search.py · L174–182](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L174-L182) |
| `ins.11`、`iPack` | 本地审稿材料包的文件检查 | [skills/mock-review/scripts/prepare_packet.py · L8–41](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/scripts/prepare_packet.py#L8-L41) |
| `ins.12` | 数值换算和精度容差 | [skills/paper-writing/scripts/number_trace.py · L28–49](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L28-L49) |
| `ins.13` | 数字筛选及输出行号 | [skills/paper-writing/scripts/number_trace.py · L62–103](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L62-L103) |
| `iLic` | 项目 Apache 许可及再分发条件 | [LICENSE · L90–119](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/LICENSE#L90-L119) |
| `iNow` | 负责会话维护当前页，方向变化时更新 | [templates/项目页.md · L3–15](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L3-L15) |
| `iChange` | 预先保存改判条件再追加观察 | [templates/项目页.md · L17–28](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/templates/%E9%A1%B9%E7%9B%AE%E9%A1%B5.md#L17-L28) |
| `iLimit` | 作者保留的选择与材料使用要求 | [PRINCIPLES.md · L7–18](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/PRINCIPLES.md#L7-L18) |
| `iStage` | 四个写作研究阶段及完工判断 | [PRINCIPLES.md · L57–66](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/PRINCIPLES.md#L57-L66) |
| `iMock` | 固定审阅材料并按是否影响主张分派 | [skills/mock-review/SKILL.md · L23–37](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/mock-review/SKILL.md#L23-L37) |
| `iOffline` | 不带联网参数时不查询也不写文件 | [skills/research-exploration/scripts/prior_search.py · L123–140](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L123-L140) |
| `iPartial` | 逐项记录失败以及有候选时的退出码 | [skills/research-exploration/scripts/prior_search.py · L149–182](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/scripts/prior_search.py#L149-L182) |
| `iNum` | 数字边界、比例换算与舍入 | [skills/paper-writing/scripts/number_trace.py · L24–49](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L24-L49) |
| `iFilter` | 过滤小整数、名称与年份 | [skills/paper-writing/scripts/number_trace.py · L52–76](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L52-L76) |
| `iResult` | 输出实际检查数和缺项 | [skills/paper-writing/scripts/number_trace.py · L90–103](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/scripts/number_trace.py#L90-L103) |
| `iTest` | 工具边界自测用例 | [tests/test_tools.py · L32–79](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/tests/test_tools.py#L32-L79) |
| `iRebut` | 对照原投稿，区分已完成证据与承诺 | [skills/rebuttal/SKILL.md · L20–32](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/rebuttal/SKILL.md#L20-L32) |
| `iFigures` | 先确定图表要说明的内容及对应关系 | [skills/paper-figures/SKILL.md · L10–24](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-figures/SKILL.md#L10-L24) |
| `iWriting` | 摘要、主张与阅读对象 | [skills/paper-writing/SKILL.md · L18–30](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/paper-writing/SKILL.md#L18-L30) |
| `iExplore` | 区分资源限制与证据，先核查旧记录 | [skills/research-exploration/SKILL.md · L32–46](https://github.com/CaoGongce02/insight-research-skills/blob/17feca2813e65fa6da6639da631d9b5f37989d32/skills/research-exploration/SKILL.md#L32-L46) |

## 协议及许可文档

- [OSI · AGPL 第十三条](https://opensource.org/license/agpl-3.0)
- [OSI · MIT 许可](https://opensource.org/license/mit)
- [Apache · Apache 2.0 第四条](https://www.apache.org/licenses/LICENSE-2.0)
- [OpenAI · Codex App Server 官方协议](https://developers.openai.com/codex/app-server/)
- [Google · Antigravity 的 ACP 说明](https://antigravity.google/docs/ide/extensions/acp/)
