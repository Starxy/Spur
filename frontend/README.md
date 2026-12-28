# Spur V2 开发与复验

[使用本机工作台](../docs/本机工作台.md) · [界面约定](../DESIGN.md)

前端使用 React、TypeScript 和 Vite。浏览器只调用本机 FastAPI 服务。页面按单聊、群聊和课题查询后台已保存的状态，刷新不触发投递。测试使用合成材料、独立端口和临时库。

## 准备环境

从 V2 仓库根目录运行。使用 Python 3.12、uv 和 Node.js 24 或更新版本。

```powershell
uv sync --directory backend --frozen
npm ci --prefix frontend
```

首次运行浏览器测试前，在 `frontend` 下执行 `npx playwright install chromium`。依赖没有变动时可以跳过安装。

## 运行检查

在 V2 仓库根目录执行。运行中的工作台使用 `frontend/dist`，测试构建写入 `frontend/build/test`。

```powershell
uv run --directory backend --frozen pytest -q
uv run --directory backend --frozen ruff check
uv run --directory backend --frozen ruff format --check
npm run check --prefix frontend
npm run test:e2e --prefix frontend
```

Playwright 启动 `backend/tests/simulator.py`，只监听本机 18967。它使用真实的 HTTP 接口、存储、授权和队列，用合成答复替代运行时。没有已登录的 Codex 或 Antigravity 也能运行。该程序只供测试使用。

检查空名册、表单和模板，上传后核对原件与下载，确认引用跟随消息投递。覆盖回执丢失、重试、排队中断、撤权、切换模型服务、成员停用与恢复。窄屏还要核对 Esc 返回焦点、中文输入法、长文件名、切换单聊时的草稿和滚动路径。

团队场景在 `frontend/e2e/workflow.spec.ts`。用同一组材料验证按人授权、公告、点名、群聊转课题、从引用发起委托、返回原答、成员请示、跨页更换负责人、暂停、停止、归档和断线恢复。故意延迟侧栏请求后，已确认发送的输入框仍应能用键盘点名下一位。验证时覆盖 320、390、1280 和 1440 像素宽度。

`backend/tests/test_teams.py` 经过实际工具入口和 SQLite 队列，检查旧库升级、按角色开放工具、跨成员授权、同会话串行、并发重复提交、真实标准输入输出协议、重启、撤权、循环等待和预留答复次数。模拟成员只在测试进程中加载。

## 验证本机运行时

`.\Start-SpurV2.ps1 -Check` 会连接本机运行时，核对登录和模型，对 Codex 执行合成文件检查。不会向模型发消息。没有连接的运行时会报告具体原因。

更换运行时版本后，使用单独的合成测试环境补做真实单聊。此项会消耗所选模型的额度。

1. 给不同成员分别授权一份带随机词的清单。要求读取编号并交回随机词，再让有写入权限的成员将结果另存到 `outputs`。核对实际文件内容和命令回执。
2. 投递后关闭浏览器。等后台完成后重启本机服务，追问各自上一轮的随机词。追问中不要重复随机词。核对工作记录中接续的会话和工具使用情况。
3. 收回材料。检查新会话没有旧材料、旧工作区、原答引用和之前的随机词。另测运行中的中断，核对是否取得确认。
4. 另用[跨运行时委托示例](../docs/本机工作台.md#试一次跨运行时委托)。两种运行时交换负责人，使用不同的原件编号。只输入一次目标，关掉页面。核对名册查询、真实派工、同伴直接问答、独立读取、提交和原会话接续。只收到自然语言答复不算正式交回。
5. 在独立测试服务暂停领取工作，等结果与待投递记录一起入库，记录原操作号后重启。确认答复用原号接续，负责人只提交一次。只有投递前就已保存的请求才可自动继续。
6. 在运行中和结束后，按原生会话编号核对 Spur 专用目录和个人应用的会话列表，确认没有测试工作区或线程进入个人历史。不要向仓库提交个人登录、原生会话、真实工作材料和本机验证记录。

## 代码入口

- `frontend/src/main.tsx` 管导航、连接和路由。成员设置、材料权限和单聊分别位于 `Members.tsx`、`Files.tsx` 和 `Chat.tsx`，消息与工作记录在 `Turn.tsx`。
- `Rooms.tsx` 管课题和群聊设置，`Room.tsx` 管资料栏和切换，`RoomMessages.tsx` 管发送，`RoomTimeline.tsx` 展示消息、委派、报告与决定。
- `backend/spur/rooms.py` 保存课题、分工、群历史、委托和投递。`collaboration.py` 核对成员身份、权限和工作关系，处理协作工具。
- `backend/spur/service.py` 负责成员与授权版本。`jobs.py` 在数据库事务中领取和记录工作，`worker.py` 分配后台执行并核对缺失回执。
- `codex.py` 与 `antigravity.py` 处理原生协议。`bridge.py` 按本轮身份提供材料与协作 MCP 工具，`materials.py` 负责鉴权和版本校验，`workspace.py` 管理工作区和交回文件。
