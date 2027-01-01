# Spur V2 开发与复验

[使用本机工作台](../docs/本机工作台.md) · [界面约定](../DESIGN.md)

前端使用 React、TypeScript 和 Vite。桌面版通过 Electron 的本地协议加载界面，用管道访问进程内的 FastAPI 应用。网页兼容入口通过本机 HTTP 访问同一套接口。页面按单聊、群聊和课题查询后台已保存的状态，刷新时不会发送消息。测试使用合成材料、临时库和独立进程。

## 准备环境

从 V2 仓库根目录运行。使用 Python 3.12、uv 和 Node.js 24 或更新版本。

```powershell
uv sync --directory backend --frozen
npm ci --prefix frontend
npm ci --prefix desktop
```

首次运行浏览器测试前，在 `frontend` 下执行 `npx playwright install chromium`。依赖没有变动时可以跳过安装。

## 发布 Windows 桌面版

提交到 `main` 或发起拉取请求后，[GitHub Actions](../.github/workflows/windows.yml) 会在 Windows 上检查后台、构建桌面包并验证解压后的首次连接和重启。桌面构建包含前端类型检查。完整的网页端到端测试和本机沙箱测试按下文单独运行。

发布前确认 `desktop/package.json`、`frontend/package.json` 和 `backend/pyproject.toml` 的版本一致，锁文件已更新。为通过检查的提交创建带注释的 `v主版本.次版本.修订号` 标签，用标签注释填写发布说明。推送该标签后，工作流会重新构建并测试，核对 SHA-256，再将桌面包、技能包和两份校验文件发布到 [GitHub Releases](https://github.com/Starxy/Spur/releases)。

如果标签已推送但尚未创建 Release，可在 [Windows CI and release](https://github.com/Starxy/Spur/actions/workflows/windows.yml) 选择「Run workflow」，使用 `main` 上的工作流，填写原标签名重新构建和发布。

## 运行检查

### Windows 桌面

在仓库根目录依次运行。桌面开发和窗口测试构建到 `frontend/build/desktop`。同一时间只运行一次桌面界面构建。测试不会接手正在使用的工作台。

```powershell
npm --prefix desktop test
npm --prefix desktop run test:window
npm --prefix desktop run test:team
npm --prefix desktop run test:import
uv python install 3.12 --no-bin
npm --prefix desktop run package
npm --prefix desktop run test:sandbox
npm --prefix desktop run archive
npm --prefix desktop run test:installed -- --archive
npm --prefix desktop run test:installed -- --archive --codex
```

- `test:window` 使用真实 Electron 窗口和临时 Python 服务，模拟模型、登录确认和文件选择。验证四种宽度、键盘返回、保留未发送草稿、断线恢复、原件另存、技能版本冲突、目录用途和撤权。
- `test:team` 用临时本机目录验证选择文件夹、`#` 引用、读取与写回、修改前后对照、还原、切换只读和重新打开。系统选择器和模型回答使用替身，IPC、工具、数据库和磁盘改动实际执行。另验证空名册、已有成员、重新打开已有课题、按成员分配、单聊和课题的 `$` 选择器。用键盘从待办打开委托草稿、取消并检查焦点，再从报告进入原委托、返回工作台。`test:import` 核对文件夹、多技能 ZIP、错误恢复、原包导出与重导入，以及 Office 文件的提取和版本核对。二者均覆盖 320、390、1280 与 1440 像素宽度。
- `test:sandbox` 需要本机 Codex 命令行及可用的 Windows 沙箱。用独立空配置检查 10 份自动发现入口和 Nature 共享参考的读取权限。用打包的 Python 运行原版预测矩阵检查、头脑风暴记录创建和校验脚本，核对跨页读取、文件写入、重复调用和撤权。已有 Spur 专用登录时，`npm --prefix desktop run test:sandbox -- --connected` 还会用受控 Python 重新运行脚本并比对结果。以上测试只执行本地命令，不创建模型对话。
- `archive` 验证 ZIP 内每个文件并生成 SHA-256。`test:installed` 把压缩包解压到含中文和空格的路径，用精简的 PATH 和临时用户目录两次启动 `Spur.exe`。测试用 Windows 自带的 .NET Framework 编译 `desktop/tests/Provider.cs`，模拟两种命令行，依次检查未安装、安装后重新检测、取消登录、仅登录 agy 并开始使用、补连 Codex 和重启跳过引导。加 `--codex` 交换登录顺序。测试不会登录个人账号，也不会请求模型答复。
- 只有测试进程会开启临时调试端口。两次运行还核对桌面窗口、单实例、默认回复人、课题目录及其中原件的持久化、用井号引用材料时不会发送消息、技能持久化和脚本启停。省略 `--archive` 可直接测试发布目录。

### 后台与网页兼容入口

在 V2 仓库根目录执行。运行中的工作台使用 `frontend/dist`，测试构建写入 `frontend/build/test`。

```powershell
uv run --directory backend --frozen pytest -q
uv run --directory backend --frozen ruff check
uv run --directory backend --frozen ruff format --check
npm run check --prefix frontend
npm run test:e2e --prefix frontend
```

Playwright 启动 `backend/tests/simulator.py`，分别用本机 18967 至 18974 跑单聊、团队、环境、科研协作、课题任务、自主研究、工作台和首次连接八组测试。每一组独占一份临时库，避免其他场景的成员影响空工作台验证。它使用真实的 HTTP 接口、存储、授权和队列，用合成答复替代运行时。没有已登录的 Codex 或 Antigravity 也能运行。该程序只供测试使用。

单独复验首次连接可运行 `npm run test:e2e --prefix frontend -- --project=connections`。检查无可用模型时的提示、跳过和重试、只连接一个服务时的成员配置、登录失效后的恢复及未发草稿。截图保存在 `frontend/test-results`。后端对应 `test_connections.py` 和 `test_welcome.py`。

单独复验首页可运行 `npm run test:e2e --prefix frontend -- --project=home`。用空工作台、单个课题和多个课题，检查从请示、任务、报告进入原件后能沿原路返回。窄屏实际点击左上角并用键盘走一遍，核对筛选、滚动和焦点。对照未分派、分工变更、待确认和发送异常，确认打开草稿、阅读报告和确认任务完成都不会发送新消息。模拟首次读取和追加报告时断线，确认已有报告可读、重试时不会重复发送消息。后端 `tests/test_inbox.py` 另测仅发给委托人的结果、失效授权、暂停与归档、异常去重和待核对的结果。

用 `npm run test:e2e --prefix frontend -- --project=autonomy` 从课题分工为一人授权资料集，回查检索回执与原文。对照 320、390、1280 和 1440 像素的界面，检查关闭原件后焦点逐级返回，查看记录不会发送新消息。后端 `test_library.py` 覆盖同名版本、跨课题干扰、短词、翻页、撤权和工作区隔离。

单独复验课题概览可在仓库根目录运行 `npm run test:e2e --prefix frontend -- --project=planning`。核对同一课题内的任务、分工、讨论切换、草稿隔离、引用结果、完成和重开。模拟保存失败、调整授权后回查、记忆变更、题录断线和切换来源。浏览器测试用替代的题录响应。要取桌面截图，可把 `SPUR_TEST_SHOTS` 环境变量设为已存在的临时绝对目录，运行 `npm --prefix desktop run test:team`，再恢复原环境。见[界面设计与验证](../docs/科研工作台界面设计与验证.md)。

单独复验科研协作可在仓库根目录运行 `npm run test:e2e --prefix frontend -- --project=research`。用两段单聊验证筛选、草稿和返回。给同名原件不同内容，验证输入 `#` 后按版本选择、定位和逐层退出。群公告只能提示全组共同获准的原件。对照每份材料的版本、摘要和精确位置，检查检索失败后重试、缺失读数、成员笔记和同题会商。打开记录之前和返回之后核对投递数。

确认空名册和课题列表没有示例入口，再通过测试接口准备核对任务。检查重复创建、打开已有课题和编辑委托，确认发送前没有模型轮次。让两位成员分别答复，在“报告与决定”中核对同轮回执、请示方案和实际答复。模拟另一窗口先答，旧窗口保留未发文字。长报告中只把明确的行内编号链接到已送达来源，代码块、未知编号和普通链接保持原样。逐层按 Esc 回到触发位置。

后端对应 `test_example.py`、`test_discussions.py`、`test_decisions.py`、`test_literature.py`、`test_tables.py`、`test_research.py` 和 `test_notebook.py`。在 `backend/tests` 中查看。表格用同一联合键区分共同编号、一一对应和有限数值。文献用同 DOI 不同摘要、单有标题、零命中和无法解析的题录验证覆盖范围。给工具执行途中撤回权限，结果不能写入新记录。真实模型的[合成材料会商试验](../docs/科研会商实测.md)与界面模拟分别复验。

检查空名册、表单和模板，上传后核对原件与下载，确认引用跟随消息投递。覆盖回执丢失、重试、排队中断、撤权、切换模型服务、成员停用与恢复。窄屏还要核对 Esc 返回焦点、中文输入法、长文件名、切换单聊时的草稿和滚动路径。

单聊用两个页面复验授权。让一个页面继续展示旧名册，在另一页更换运行时或修改模型和终端。回到旧页面打开单聊，核对发送栏、授权窗口、会话设置和实际投递。再在确认窗口打开后变更成员，旧窗口不得代为确认。模型列表中故意保留其他可用型号但移除默认型号，创建表单应等待明确选择。

成员管理场景在 `frontend/e2e/members.spec.ts`，独立模拟服务使用端口 18975。覆盖个人资料与能力分开保存、授权变更清单、跨窗口新增工作、停用与移交、成员主页的真实记录和分派流程。设置环境变量 `SPUR_TEST_SHOTS=1` 后，成员测试会把四种宽度的合成数据截图写到仓库下的 `tmp/spur-member-review/`。

团队场景在 `frontend/e2e/workflow.spec.ts`。用同一组材料验证按人授权、公告、点名、群聊转课题、从引用发起委托、返回原答、成员请示、跨页更换负责人、暂停、停止、归档和断线恢复。故意延迟侧栏请求后，已确认发送的输入框仍应能用键盘点名下一位。验证时覆盖 320、390、1280 和 1440 像素宽度。

群聊回复模式的后台测试在 `backend/tests/test_group_chat.py`。运行 `npm run test:e2e --prefix frontend -- --project=workflows`，用三位模拟成员检查点名与自主讨论切换、成员之间的回应和追问、没有补充时跳过、停止本轮，以及跨窗口切换时保留草稿。桌面端 `test:team` 另测重新加载后保留模式、略过重复发言和切回点名。

`backend/tests/test_teams.py` 经过实际工具入口和 SQLite 队列，检查按角色开放工具、跨成员授权、同会话串行、并发重复提交、真实标准输入输出协议、重启、撤权、循环等待和预留答复次数。模拟成员只在测试进程中加载。重点复验领取后暂停、首条消息连接后暂停、恢复早于中断确认、投递后未收到回执、取消补充要求、其他成员执行失败和提交结果后发生的运行失败。

环境与文件场景在 `frontend/e2e/resources.spec.ts`。复验技能导入、切版、导出再导入、MCP 连接失败后重试、成员与课题逐级授权、关闭页面后继续交接、原版下载、从报告查看复核意见与键盘返回。确认允许重新运行送审脚本不会同时授予运行自编程序或使用原生命令行的权限。取消“读取已提交的文件”后，“重新运行送审脚本”也应关闭。

`backend/tests/test_work.py` 经过实际授权、工具调用、版本快照和队列。用本机合成 HTTP 服务覆盖服务定义变更、未授权工具和不符合定义的参数。分别验证仅存摘要、逐级授权保存原文、调用中撤权、停服后读取长正文和校验失败。测试替换沙箱进程执行，分别检查相同、不同、缺失的输出，核对撤权、操作号去重、提交中途失败回滚，以及文件未完整读取时的复核限制。

文件复核另测取消后再次送审。核对原请求已中止、同一操作号不重投、新操作号重新指定原先送审的文件。没有重新送审时，补充文字不能授予文件权限。正式报告要分别核对仅文字、缺少约定文件、部分文件已审、不同复核意见和已提交但未送达的文件。确认研究者看见的交付范围与成员收到的范围分别计算。

`backend/tests/test_followthrough.py` 覆盖同名分批交付、重新运行的结果与人工判断有分歧、待核对结果的数量、结束等待与改派、复核权限和会话隔离。复查历史报告时确认没有新增模型投递。浏览器复验时，从“后台工作”打开待核对课题，按任务编号找到缺少的文件，查看重新运行前后的差异。分别测试催交、结束等待、通知失败后重试和 Esc 返回。只有作者具备读取权限时，发送按钮应禁用，折起约定区域后仍应显示原因。

研究目标和后续委托的用例在 `backend/tests/test_goals.py` 和 `frontend/e2e/workflow.spec.ts`。先提交一份缺少映射表的报告，只追加映射表，确认旧报告允许继续，换接收人后旧内容消失。标注一份原件，从新委托返回它和来源报告。另测预览失败、回执丢失、撤权后恢复、独立复核隔离、执行时修订和并发提交结果。预设在 `frontend/e2e/resources.spec.ts` 验证。复验时用同份材料比较桌面和窄屏，长报告加载后输入框仍应可见。

自动跟进在 `backend/tests/test_supervision.py` 和 `frontend/e2e/workflow.spec.ts` 复验。检查默认关闭、授权和暂停确认、同一请求一次催交、目标累计额度、两位成员乱序完成、重启及独立复核会话。暂停期间查看记录不能触发成员继续工作。模拟等待决定、未收到回执、撤权和明确失败，分别核对原处理路径。

在协作工具测试中，让一位成员先提交结果，另一位仍在运行。自动跟进开启时，后续轮次改写原问题重派应被拦住，追加不同工作需指明同一成员仍在处理的原委派。检查拒绝不占额度，确认不替代原答复，过期、跨成员和重复操作号分别处理。关闭或暂停时保持手动委派行为。

数字核对在 `backend/tests/test_evidence.py` 和上述浏览器用例复验。先用两行数据制造 30 与 300 的差异，检查错误没有生成正式报告。更正数值或在报告中说明限制后，从报告返回数字来源、其他成员的原任务或异议。再给一份映射表追加新版本，确认继续研究时的预览只标出相关数字。窄屏还要展开长列名、行号和来源链接，验证焦点与返回路径。对照组和修改版使用同一批合成记录。

## 验证本机运行时

`.\Start-SpurV2.ps1 -Check` 会连接本机运行时，核对登录和模型，对 Codex 执行合成文件检查。不会向模型发消息。没有连接的运行时会报告具体原因。

更换运行时版本后，使用单独的合成测试环境补做真实单聊。此项会消耗所选模型的额度。

1. 给不同成员分别授权一份带随机词的清单。要求读取编号并在答复中写出随机词，再让有写入权限的成员将结果另存到 `outputs`。核对实际文件内容和命令回执。
2. 投递后关闭浏览器。等后台完成后重启本机服务，追问各自上一轮的随机词。追问中不要重复随机词。核对工作记录中接续的会话和工具使用情况。
3. 收回材料。检查新会话没有旧材料、旧工作区、原答引用和之前的随机词。另测运行中的中断，核对是否取得确认。
4. 另用[跨运行时委托示例](../docs/本机工作台.md#试一次跨运行时委托)。两种运行时交换负责人，使用不同的原件编号。只输入一次目标，关掉页面。核对名册查询、实际分工、成员之间的直接问答、独立读取、结果提交和原会话接续。只有自然语言答复不算正式提交结果。
5. 在独立测试服务暂停领取工作，等结果与待投递记录一起入库，记录原操作号后重启。确认答复用原号接续，负责人只提交一次。只有投递前就已保存的请求才可自动继续。
6. 按[实验与复核示例](../docs/本机工作台.md#试一次实验和独立复核)设置三位成员。交换实验者和复核人的运行时，更换样本使结果反向或并列。核对输入版本、技能查阅、外部工具的独有编号、脚本版本、实际退出码、提交的文件、复核意见和报告。保存作者和复核人各自的合成文件，按原始字节核对同一份源码和输出。再禁止重新运行送审脚本，确认界面不会显示脚本已成功运行。
7. 在运行中和结束后，按原生会话编号核对 Spur 专用目录和个人应用的会话列表，确认没有测试工作区或线程进入个人历史。不要向仓库提交个人登录、原生会话、真实工作材料和本机验证记录。
8. 核对新建和接续轮次的连接记录。Codex 的 `gpt-6.2-sol` 应返回 `reasoningEffort=high`，Antigravity 的 `gemini-4-hydrogen` 应返回 `thought_level=high`。先在独立服务用合成材料验证，避免改变个人应用的模型偏好。可在后台领取待发送的任务结果后、写入 `sent_at` 前暂停，再在第一次送审还排队时取消。核对原任务的结果只投递一次、负责人收到失败通知后能继续工作、重新送审仍使用原件。关闭测试工具服务，再从报告核对获准保存的正文。
9. 选择“每次送审新开独立会话”。先让复核人接普通任务，用同一份合成输入手算并提交结果，再请实验员独立编写和执行代码，最后把原版程序和两张结果表一起送交该复核人。核对两次原生会话编号和工作目录均不同，负责人原会话正常接续。按原始样本独立重算每行，再逐字节对比重新生成的文件和正式提交的文件。

固定合成科研题和原生运行时的对照命令见[真实智能体对照评测](../docs/真实智能体对照评测.md)。默认只打印计划，明确加 `--live` 才发送题目。真实调用与浏览器模拟分开报告。

## 代码入口

- `frontend/src/main.tsx` 管连接和路由。`Home.tsx` 与 `backend/spur/inbox.py` 汇集跨课题待办和报告。`Navigation.tsx` 组织会话列表与工作入口。成员设置、材料权限和单聊分别位于 `Members.tsx`、`Files.tsx` 和 `Chat.tsx`，消息与工作记录在 `Turn.tsx`。
- `MaterialMentions.tsx` 插入已授权版本，`ResearchLog.tsx` 展示检索与对表记录，`Discussions.tsx` 汇集同题答复，`ReportBody.tsx` 在报告正文定位来源。
- `Rooms.tsx` 管课题和群聊设置，`Room.tsx` 管资料栏和切换，`RoomMessages.tsx` 管发送，`RoomDirectory.tsx` 管目录和修改记录，`MaterialMentions.tsx` 提供文件与技能选择。`taskProgress.ts` 汇总委托状态，供概览、群聊和任务列表共用。`Reports.tsx` 管报告列表和单条阅读，`RoomTimeline.tsx` 展示消息、委派、报告与决定。
- `ProjectOverview.tsx` 与 `QuestionEditor.tsx` 展示关注的问题、分工和历史结论，`Memory.tsx` 管团队、课题与任务笔记，`Discovery.tsx` 预览公开题录。后端分别见 `backend/spur/agenda.py`、`memory.py`、`discovery.py`。
- `Resources.tsx` 管理技能版本，`MCPServers.tsx` 管理外部 MCP 服务，`WorkFields.tsx` 复用成员设置和课题内授权。`backend/spur/resources.py` 校验权限，`mcp_servers.py` 管理服务与工具清单，`external.py` 负责传输。
- `backend/spur/rooms.py` 保存课题、分工、群历史、委托和投递。`collaboration.py` 核对成员身份、权限和工作关系，处理协作工具。
- `backend/spur/service.py` 负责成员与授权版本。`jobs.py` 在数据库事务中领取和记录工作，`worker.py` 分配后台执行并核对缺失回执。
- `Goals.tsx` 显示判断标准、来源预览和历史。`backend/spur/goals.py` 维护委托目标与修订，`continuation.py` 按接收人和历次授权筛选来源，`receipts.py` 记录每次领取、连接、发送与结束。
- `ResearchChecks.tsx` 显示跟进状态、数字来源、更正和异议。`backend/spur/supervision.py` 在正式结束时检查待办和额度，`evidence.py` 核对表格数值、依赖版本和解决依据。
- `codex.py` 与 `antigravity.py` 处理原生协议。`bridge.py` 按本轮身份提供材料与协作 MCP 工具，`materials.py` 负责鉴权和版本校验，`workspace.py` 管理工作区和输出文件。
- `work_tools.py` 核对可选 MCP 操作，`handoffs.py` 负责正式文件交接和复核凭据，`deliverables.py` 对照约定的文件清单、实际提交的文件和对应版本的复核意见。`python_env.py` 创建并检查受控 Python 环境，`experiments.py` 负责执行程序、重新运行送审脚本和比对输出。
