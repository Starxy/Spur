# Spur 本地核查与报告服务

[科研看板启动与复验](../frontend/README.md) · [核查接口](../docs/contracts/m1-01.openapi.yaml) · [R17 样例](../docs/examples/r17/README.md) · [验收记录](../docs/研发/M1-04验收.md)

学生登记清单、预测结果和日志，提交一个核查问题。服务保存原始字节、问题和版本，返回可重复查询的任务地址。只启动 API 时任务停在 `Ready`。工作进程默认做[覆盖核查 C1](../docs/研发/M1-02验收.md)，加 `--accept-reports` 可接续[报告验收](#acceptance)。另行授权并指定任务后可取得[数据角色的诊断候选](../docs/研发/M1-03验收.md)。查询、验收和重启均不会发起推理。

<a id="test"></a>

## 复验受理、核查、诊断与正式报告

所有命令都在 `backend/` 运行。使用已有的 Python 3.12 环境，运行依赖和测试依赖分别见 [pyproject.toml](pyproject.toml) 的 `dependencies` 和 `dev`，版本见 [uv.lock](uv.lock)。以下示例中的 `python` 指这个解释器。运行测试无需设置开发令牌或准备开发库。

```powershell
python scripts/run_tests.py -q --strict-config --strict-markers -W error
```

[运行脚本](scripts/run_tests.py)调用已有的 `pg_virtualenv` 和 PostgreSQL 16。Windows 使用 WSL 的 Ubuntu 发行版，Linux 直接以普通用户运行。需要 Linux 环境中已有 Python 3、`psql` 和相应的 PostgreSQL 工具，且可经本机回环端口访问。脚本不安装依赖。它选择临时端口，核实数据目录，将短期连接信息交给 pytest，退出时关闭临时实例。可加 `-k a04` 单独验证双进程争用。

已经在隔离环境里提供 `SPUR_TEST_DATABASE_URL` 时，可直接运行 `python -m pytest -q`。只接受 `postgresql+psycopg`、回环主机、显式非 5432 端口和无查询参数的连接。连接须指向 `pg_virtualenv -t` 创建的 PostgreSQL 16，并允许新建测试库。测试只在本轮新建的随机库上迁移和清理。缺少连接、与开发库相同或不能确认隔离时停止。详见[测试库保护](tests/database.py)。

<a id="start"></a>

## 启动可跨进程保留数据的本地服务

另备专用 PostgreSQL 16 开发库。通过本机环境提供 `SPUR_DATABASE_URL`，驱动名使用 `postgresql+psycopg`。不要使用真实研究库。以下 PowerShell 示例在当前会话生成随机开发凭据，保留这个会话以便重启或发起请求。

```powershell
$env:PYTHONPATH = (Resolve-Path -LiteralPath .\src).Path
$env:SPUR_ENV = 'development'
$env:SPUR_DEV_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m alembic upgrade head
python -m spur.seed_dev --project R17
python -m uvicorn spur.main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

- 迁移只建结构。用 `python -m alembic upgrade head --sql` 可离线预览 SQL。种子命令只创建合成 R17 和主责学生。再次运行不会修改已有项目或恢复成员权限。库内有普通课题时，命令拒绝写入。
- 服务仅供本机开发。凭据只映射合成 R17 的预置学生。非开发环境、无凭据、数据库不可用或迁移版本不符时，应用不会启动。不要把令牌或连接串写入仓库、样例或日志。
- 重启只需最后一条命令。恢复使用原来的开发库，先查回执中的地址。自动测试产生的任务随临时实例清理。

## 领取并核查 R17

升级时先停旧服务，对同一专用开发库执行 `python -m alembic upgrade head`。已有课题无需重新播种。另开终端，在 `backend/` 沿用相同的 Python、`PYTHONPATH`、`SPUR_ENV=development` 和 `SPUR_DATABASE_URL`。工作进程不使用学生令牌。

```powershell
python -m spur.worker --once
```

一次先检查可恢复任务，再最多领取一项。去掉 `--once` 可持续处理。用原任务地址查看 `coverage` 或 `inputError`。失联的本地尝试在 60 秒租约到期后由工作进程接手。处理过任务的库保留消费和尝试历史，迁移会拒绝降回首单版本。

<a id="model-access"></a>

## 模型接入与授权

默认由后端通过 Chat Completions 接口访问 `http://192.168.100.10:18443/v1` 上的 `qwen4-35b-open`。工作台和后台进程应使用同一份配置。HTTP 没有传输加密，仅在可信网络中使用合成材料。关闭 Europe PMC 公开检索只影响检索工具。

Windows 上首次配置或更换令牌时，在 `backend` 目录运行 `python scripts/set_model_key.py`，在隐藏提示中输入令牌。脚本按当前 Windows 用户、服务地址和模型名保存到系统凭据管理器。服务端可通过 `SPUR_MODEL_BASE_URL`、`SPUR_MODEL_NAME` 更换接收方，或由受控环境注入 `SPUR_MODEL_API_KEY` 覆盖系统凭据。不要把令牌写到项目、前端或启动参数中。更换配置后重启对应工作台。启动器不下载模型。

[接收方配置](src/spur/model_access.py)默认选择 `SPUR_MODEL_PROVIDER=chat_completions`。[传输层](src/spur/diagnosis/chat.py)用 `GET /models` 确认模型名，每次推理最多发出一次 `POST /chat/completions`，不跟随重定向，不自动重试或改用其他模型。`modelBinding` 是协议、地址和模型名的公开摘要，无法证明服务背后的权重版本。旧的回环适配器只在显式配置 `SPUR_MODEL_PROVIDER=ollama` 且存在原固定版本时可用。

- 讨论和团队研究从课题 GET 获取 `modelBinding`，发起请求时原样带回。讨论只自动附上同一接收地址和模型的近期发言。用户明确引用的旧答复按本次选择发送。分组复查使用 `team_review_5`。笔记不触发推理。
- 日志诊断从任务 GET 的 `diagnosisModel` 读取接收方，提交 `one_model_request` 和对应的 `modelBinding`。服务端校验摘要，客户端无法指定其他地址。旧的本机授权不能转给网络服务。
- 历史记录按原模型展示。切换接收方时，请用新的授权开始下一轮。用 `tests/test_chat_completions.py` 可在隔离的模拟服务上复验，测试不会请求上述默认地址。

## 对合成 R17 发起一次受限诊断

仅限主责学生本人登记的三个合成版本。先在原任务地址确认 C1 有异常。把回执中的任务号放入 `$taskId`，把任务中的 `inputs.log` 放入 `$logRev`。第一条命令预置该任务的本地演示授权，允许数据角色在一小时内查看必要计数、前 32 个缺项和下列闭区间内的日志行。重复运行不能扩大范围或恢复撤权。第二条才会尝试一次推理。

```powershell
python -m spur.diagnose grant $taskId --log-rev $logRev --first 3 --last 3
python -m spur.diagnose run $taskId
```

诊断沿用授权时的接收方。缺合格执行端时保留 C1 并显示 `diagnosis_executor`。没有合格的日志行时显示 `diagnosis_fragment`。有候选时状态为 `Review`。断线或回执不明时显示 `Reconcile`，按原操作号人工核实，不重新发送。详见[边界与实测](../docs/研发/M1-03验收.md)。

<a id="acceptance"></a>

## 验收并按原任务号查回报告

先迁移至 `head`。完整无异常的核查进入 `Waiting / acceptance`，异常样例有合格诊断才会进入 `Review`。以下两种方式任选其一，使用与 API 一致的专用开发库和 Python 环境。

```powershell
# 只验收指定任务。可加 --generation 1 限定来源代次。
python -m spur.acceptance $taskId
# 持续处理本地核查与验收。加 --once 只执行一轮。
python -m spur.worker --accept-reports
```

原地址的 `Delivered` 和非空 `report` 表示报告已保存，重复验收只返回 `already_delivered`。若 `comparisonBlockedByCoverage` 为真，报告可以查阅，比较仍要等。完整覆盖只解除覆盖条件。两种报告都不会提交计算。验收退回时看 `acceptanceFailure`，保留原材料和 C1。权限或原件有问题先核实原授权与来源。更换材料需另行受理。原调用待核实时不能靠重启或刷新重发。

<a id="requests"></a>

## 从文件到任务

路径前缀为 `/api/v1/projects/R17`，每次请求都带 `Authorization: Bearer <本机开发凭据>`。登记材料和受理核查还要带 `Idempotency-Key`。发送前保存键、原问题和文件，收到响应后保存版本与任务号。

| 操作 | 传入 | 成功时记下 |
| --- | --- | --- |
| `POST /artifacts` | 每次一份 `multipart/form-data`，包含 `file`、`kind`、`source`。依照[固定顺序](../docs/examples/r17/README.md)分别提交 E1、P1、L1 | `201`，保存三个 `rev` 和各自的摘要 |
| `POST /analyses` | 把[请求样例](../docs/examples/r17/api/create.json)中的三个别名替换成真实 `rev`，以 `application/json` 发送 | `202`，保存 `taskId` 和 `statusUrl` |
| `GET /tasks` | 使用当前身份 | `200`，返回本人仍可读的最近 12 项任务 |
| `GET /tasks/{id}` | 使用受理时的 `statusUrl` | `200`，核对原问题、三个输入、规则及任务状态 |
| `POST /tasks/{id}/diagnosis` | 本人核对任务修订号、代次、日志版本和行范围，显式同意一次诊断 | `202` 表示已受理，在任务原地址查看诊断和验收进度 |
| `GET /artifacts/{rev}/content` | 逐项使用任务中的版本 | `200`，核对下载字节和登记摘要 |

同一操作响应丢失时，沿用原键和原内容。改变问题或材料后要单独表达新意图。重放先看现有权限。服务返回 `503` 时保留键，用 `requestId` 定位原因。请求和错误的完整样例见[验收记录](../docs/研发/M1-01验收.md#wire)。

单文件最多 1 MiB，上传正文最多 2 MiB，分析正文最多 32 KiB。只接受非空、无 NUL 的 UTF-8 文本。每个进程最多同时缓冲八个写请求，剩余请求在占用数据库连接之前等候。文件名不参与寻址或去重，BOM 与换行按字节保留。

## 科研看板的本机接口

仓库根目录的 [Start-Spur.ps1](../Start-Spur.ps1) 启动独立数据库、核查与验收进程和[本机应用](src/spur/workbench.py)。普通 API 不挂载自动取得身份、静态网页和课题讨论路由。演示身份只适用于本机合成数据。

本机首页打开[分子调控网络构建](../docs/examples/scikg/README.md)，核查请求带 `X-Spur-Study: scikg`。血管切片仍用 `vessel`，缺少该请求头的旧请求仍按 R17 处理。预置看板在首次写入时保存，已有同名看板优先。首次操作可以直接提交核查。任务受理与看板绑定在同一事务内完成。核查读写、报告引用和最近任务均核对所属看板。全部看板归同一人，不能把这个请求头用作访问凭据。

[示例看板](src/spur/research/scikg.py)只定义问题、角色和分工。短答文件的 `score` 表示模拟可解析状态，窗口文件的同列表示预设候选。覆盖程序不解释该列。复验题面与答案分离、缺项补回和窗口引用见 [test_coverage.py](tests/test_coverage.py)。

[课题接口](src/spur/research/api.py)的前缀为 `/_local/projects/R17/research/{study}`。GET 读取当前版本、课题列表、成员、卡片、讨论和可读报告。POST 按版本执行一项编辑，版本冲突返回 409。向 `/messages` POST 会为每名受邀成员保存一个独立操作号。同一消息编号重投不会再次请求模型。问答失败或回执不明时保留原操作号。普通笔记不触发推理。

看板、消息和受邀成员快照见[数据库迁移](migrations/versions/0005_research.py)，核查归属见[课题关联](migrations/versions/0006_study_tasks.py)。负责人提出的建议经人确认后只生成普通卡片。查看、移动、编辑卡片不会改变正式报告或批准比较。

<a id="inquiries"></a>

### 任意看板上的团队研究

本机工作台的 `/_local/projects/R17/research/{study}/inquiries` 由[课题路由](src/spur/research/api.py)提供。研究问题默认来自当前看板，可单独填写 `focus`。原件使用独立的 `research` 类型，不能填入覆盖核查的三个输入槽。普通 API 不提供这些原件的下载入口。

| 请求 | 生效条件与结果 |
| --- | --- |
| `POST`，`action=start` | [提交字段](src/spur/research/inquiries/__init__.py)包括 32 位十六进制操作编号、看板版本、`consent=team_goals_v3`、材料和本轮选项。每份材料提供 `name`、`text`，或用 `parent` 指向同课题旧轮并引用该轮的 `rev`。原件、成员、有效工具范围和首个请求在一次事务中保存 |
| `GET`，可选 `?run={id}` | 当前轮与最近 20 次记录的索引。明确编号可重开更早记录。读取不会调用模型 |
| `GET /{run}/sources/{source}` | 按轮次核对原件、权限和完整性后返回对应文件的版本和正文。文件标识如 `M1` 仅在本轮内有意义 |
| `POST`，`action=stop` 或 `resume` | 停止后不再派工。只有预检未通过且明确未发出请求时，才可带原 `operationId` 继续。请求结果未知时保留凭据，不自动重发 |

[后台执行器](src/spur/research/inquiries/worker.py)由 `--team-reviews` 启用。每步先检查授权，再领取一次模型调用。提交结果时重新检查授权、动作和已保存的结果摘要。重开记录不会运行历史代码或重新检索文献。旧协议 `local_inquiry_9` 可继续读取，配置过角色工具的课题不能用它新开研究。[迁移](migrations/versions/0009_agent_turns.py) · [决策与权限](src/spur/research/inquiries/team.py) · [工具执行](src/spur/research/inquiries/operations.py) · [复验与限制](../docs/研发/自主研究验收.md)

课题 GET 返回 `toolbox.tools` 和 `toolbox.presets`。编辑成员沿用看板版本号。省略 `tools` 保留原设置，传 `null` 恢复预设，传 `[]` 明确关闭。新角色只有公共工具。提交时 `scopes` 按成员 ID 指定子集，不能扩大，`online` 默认关闭。没有文件时需开放 Europe PMC 检索并有成员能用。全队 `maxTurns` 可取 6 至 48，默认 24。成员每次受托的 `maxCalls` 可取 1 至 12，默认 5。分工、修订、交回、结论与核对均占模型请求预算。

#### 目标、委派与停止

先升级至 `head`，含[目标状态](migrations/versions/0010_inquiry_goals.py)与[授权摘要](migrations/versions/0011_inquiry_mandate.py)。创建时保存本轮完整授权的摘要，派发和接收时核对。旧轮以迁移时内容为起点。旧轮和旧客户端的 `team_tools_v2` 保留原来的直接交回语义。新工作台以 `team_goals_v3` 开始，沿用 `inquiry/v2` 的工具和原件协议。[目标管理](src/spur/research/inquiries/goals.py)把原问题按句段保留在授权记录中，至多八项，较长问题合并相邻段，保留全文。执行计划可以更新。GET 的 `objective` 从原问题和已保存的核对决定重建，不能通过重写计划缩减目标。

- 每次通过格式和引用检查的 `answer`、`partial`、`needs_input` 或成员 `report` 都进入 `phase=review`。使用同一提供方的新请求，只有核对动作 `assess`。核对者看到当前任务的原话、候选答复、可见依据和权限，不能执行工具。每次请求有单独操作号和回执。中断后按已保存的阶段领取，不能重发结果未知的调用。
- 成员只核对当前委派。刚接到委派就发现缺少必要输入时，可以直接说明限制，无需先调用工具。没有证据的报告可以退回调查或交回缺口，不能判为已完成。缺权限、用尽本次工具额度、无进展或修订失败时，负责人可利用已有结果重新判断。已退回的陈述不能当成证据。调度为交回、最终答复和各自核对预留请求。
- 负责人一次提交多项发现，部分通过基础检查、部分仍缺依据时，修订失败后可重新选择调查、委派或只交回有依据的内容。每次新增证据后最多给一次这样的机会，至少要留三次请求。不会将未通过的陈述写入后续上下文，也不会把通过基础检查的部分自动当成正式答复。
- `maxIdle` 可取 2 至 8，默认 3。连续操作未取得新依据时收回探索动作。相同内容的重复调阅、方法说明和工具失败不增加研究证据。同一成员在修订与无进展操作间切换时，合并计数，达到上限后结束修订。重复提交既无新依据也没多解决任何一项时，成员交回负责人。若阈值大于 2、预算充足且仍能调查或委派，负责人可再换一次方法，期间不开放原样提交完整答案。仍无进展则停止。该判据只能衡量可观察变化，无法保证每次新增内容都有用。
- 读取 `turn.answer.decision` 查看核对对象、对应的 `proposalStep`、逐项依据和决定。负责人最终状态区分 `completed`、`partial`、`needs_input`、`blocked`、`stalled` 和 `budget_limited`。格式或证据校验失败保留 `invalid`。不要把最后一次模型调用当成答复正文。同一模型核对仍可能误判，详见[对照记录](../docs/研发/目标管理与停止条件实测.md)。

#### 调用、证据与交付

`calling` 默认是 `structured`，也可选 `functions`。两种方式共用同一份动作定义与执行检查。[核对器](src/spur/research/inquiries/reviewer.py)只接受逐项评估。原生函数模式只提交当前角色可用的函数，单步只接受一个调用。相邻的同角色工具调用与返回值按调用编号配对，跨角色使用证据索引。多调用、无效参数或截断输出不会触发半次执行。新接收端实现 [Provider](src/spur/research/inquiries/calling.py)，提供接收方标识、就绪状态和单次请求回执。

可选 `deliverables` 包含 `table`、`plot`、`checked_rule`。团队计划不能增加或撤销研究者指定的必交项。工具清单的 `produces` 表示能产出的类型，实际是否交付以 `delivery.artifacts` 为准。缺少必交项时不能以 `answer` 结束。新轮的 `partial` 也经过核对，仍可继续。旧轮的 `answer` 和 `partial` 都曾记为 `answered`，要查看最后一个 `move.action` 才能区分。表格检查限于文件格式和非空数据行，无法证明内容答对了题。

多项答复以 `findings` 逐项列出结果和引用。服务端分别检查每项的引用、数字和部分对照条件，并生成供原有界面和导出使用的 `summary`、`cites`。单段历史答复保留原文。工具结果里的 `provenance` 标明材料、标注、试算或实测等来源。原文阅读范围见 `coverage`。同一结果被调阅多次不会增加独立证据。

方法说明放在 [methods](src/spur/research/methods)。可通过 `SPUR_SKILLS_DIR` 增加已审阅的本地目录，结构为 `目录/技能名/SKILL.md`。使用 [Agent Skills 格式](https://agentskills.io/specification)的只读子集。YAML 头必须有与文件夹一致的 `name` 和至多 300 字的 `description`，正文至多 2400 字，每份文件最多 16 KiB，外部目录最多 16 项。只加载说明，未执行附带脚本。完整方法按需通过 `read_skill` 阅读，不能充当证据。内容变化后重启工作台并开新一轮。

#### Python 和后台计算

Windows 使用 WSL 的 Ubuntu，Linux 直接使用 Docker。若要使用 Python，在仓库根目录显式构建[分析镜像](analysis/Dockerfile)。运行时不拉取镜像。没有镜像会把错误交回成员，其他工具可照常使用。

```powershell
wsl.exe -d Ubuntu -- docker build -t spur-analysis:1 backend/analysis
```

每次调用使用一个离线、非特权、无宿主目录挂载的容器。普通分析限时 25 秒，后台计算限时 120 秒。工作进程另开一条队列处理后台计算，同一轮等待结果后交回提交者。停止本轮会取消排队中的计算并通知正在运行的后台容器退出。执行回执未知时不会重跑。仅供本机合成材料测试。

可将 `SPUR_ANALYSIS_IMAGE` 设为本机完整镜像 ID（`sha256:` 和 64 位小写十六进制），固定用于本轮的分析环境。默认标签 `spur-analysis:1` 可变，复现实验时优先记录并指定 ID。新镜像包含文泉驿中文字体。

代码用 `files["M1"]` 取原文、`tables["M1"]` 取表格，也可以直接打开 `files/M1`。输出用 `print`。最多收录一张 192 KiB 以内的图，可直接写入 `workspace` 中的 PNG。可用 `save("样本.csv", df)`、`save("笔记.md", text)` 或直接向 `workspace` 目录写入 UTF-8 文本。支持 csv、tsv、txt、md、json，每次最多 4 份、共 32 KiB。回执中的 `access` 记录常见输入接口和路径的读取情况。它不证明计算确实依赖这些数据。

工作区从本轮可见的版本中载入最多 32 份、共 160 KiB，优先最近的文件。用 `workspace["E1/样本.csv"]` 取回文本，或按普通文件打开 `workspace/E1/样本.csv`。本次调用的版本目录会预先创建。用 `save` 保存时可省略 `workspace/` 前缀和版本目录。修改已有文件也会产生当前调用的新版本，原记录保留。普通成员需通过 `recall` 调入他人结果。负责人能复核全队结果。

候选关系只接受成员完整读到的原行或开放论文段落。两个对象的名称和原句必须能回到同一处。论文来源保留 PMCID、正文段号、检索记录与版本校验值。属性差异提示比较的是模型标注，不能替代原文核实。

逐条解释用 `annotate`，必须提供已读位置及逐字摘录。仅当标识和位置不应改变结果时，才适合用 `test_rule`。传入 `sources`、标识列 `key` 及定义 `transform(row)` 的 Python 代码。每条记录是列名到字符串的字典，限 2 至 256 条，返回短文本、布尔值或有限数值。纯文本采用 `prefix` 键，每个非空行都必须是一条“标识符 空白 正文”记录，标题行不会自动剔除。五个独立容器分别运行原件两次、替换标识、逆序、轮换，每次限时 12 秒。

任一结果变化时保留反例并拒收表。输出恒定或观察到通过 `row[key]`、`row.get(key, default)` 读取不存在的字段时，结果表留给研究者核对，不计为已交付 `checked_rule`。缺字段提示只覆盖直接观察到的访问，不能自动判定缺值的业务含义，也不覆盖所有复制字典后的访问路径。检验通过仅说明输出对这些变动稳定，仍应独立核对正确性。

#### 可选的本机扩展

MCP 是供不同程序发现和调用工具的协议。Spur 实现了 [2025-06-18 版的本地标准输入输出通信](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)、[初始化](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle)和[工具发现与调用](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)的有限子集。只接本机已有的离线容器。参数支持限定层数的对象、数组、字符串、数值和布尔值，不解析外部引用。接收文本与 `structuredContent`，声明 `outputSchema` 时还会按其校验。模型无法指定宿主程序、镜像、挂载目录或网络地址。

以下示例需先构建分析镜像。从仓库根目录创建独立的示例镜像，读取它的工具定义并保存到一个新文件。先检查清单再启用。已存在的清单不会被覆盖。

```powershell
wsl.exe -d Ubuntu -- docker build --network=none -t spur-example-mcp:1 backend/analysis/example-mcp
if ($LASTEXITCODE -ne 0) { throw '扩展镜像构建失败' }
$image = wsl.exe -d Ubuntu -- docker image inspect spur-example-mcp:1 -f '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw '请检查镜像' }
$catalog = Join-Path $env:TEMP 'spur-reviewed-tools.json'
uv run --project backend --isolated --frozen --python 3.12 python backend/scripts/discover_tools.py $image.Trim() --output $catalog
if ($LASTEXITCODE -ne 0) { throw '工具清单未生成' }
Get-Content -LiteralPath $catalog -Encoding utf8
```

确认清单后在同一终端设置 `$env:SPUR_MCP_CATALOG = $catalog` 再启动工作台。它会读取这份清单，工具仓库会显示“本机扩展”。进入成员资料手动授权。工具 ID 绑定镜像和完整定义。每次调用先重新核对定义，仅发送成员提交的参数。清单或镜像升级后需重新核对授权。可用 `--tool spread` 只登记指定工具。

CLI 扩展用固定启动参数，模型只能提供通过输入结构检验的 JSON。标准输出必须是一份符合登记结构的 JSON 对象，最多 16 KiB。示例使用[数列概况定义](analysis/example-cli/tool.json)。从仓库根目录运行以下命令。

```powershell
wsl.exe -d Ubuntu -- docker build --network=none -t spur-example-cli:1 backend/analysis/example-cli
if ($LASTEXITCODE -ne 0) { throw '命令行镜像构建失败' }
$image = wsl.exe -d Ubuntu -- docker image inspect -f '{{.Id}}' spur-example-cli:1
if ($LASTEXITCODE -ne 0) { throw '请检查镜像' }
$spec = Get-Content -LiteralPath backend/analysis/example-cli/tool.json -Raw -Encoding utf8 | ConvertFrom-Json
$json = ConvertTo-Json -Depth 16 -InputObject @(@{image=$image.Trim(); argv=@('--json'); tool=$spec})
$path = Join-Path $env:TEMP ('spur-cli-' + [guid]::NewGuid().ToString('N') + '.json')
[IO.File]::WriteAllText($path, $json, [Text.UTF8Encoding]::new($false))
Get-Content -LiteralPath $path -Encoding utf8
```

核对后设置 `$env:SPUR_CLI_CATALOG = $path` 再启动工作台。两种扩展默认均未授权，需手动为课题成员选择。每次仅接收模型填写的参数，若其中包含原文也会一并传给扩展。示例只用合成材料。工作台将两份清单、方法目录和分析镜像设置同步给工作进程。

#### 复验与比较

在 `backend` 目录运行。第一条使用隔离测试接收端。第二条额外调用真实容器。第三条使用独立测试库和真实本机 Ollama，发送合成材料，打印步骤和回执。它只检查执行和回执，结论准确性须另行核对。三条命令均不修改现有工作台的课题。

```powershell
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q tests/test_inquiries.py tests/test_agent_loops.py tests/test_mcp_tools.py tests/test_analysis_jobs.py tests/test_harness.py
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q tests/live_agent_tools.py
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q -s tests/live_team.py
```

从团队研究页导出两轮 JSON 后，使用 `uv run --isolated --frozen --python 3.12 python scripts/review_inquiries.py before.json after.json`。第一份作为基准，逐份列出材料与配置差异、调用数、失败原因、交付缺口和可复核的步骤摘要。退出码 1 表示记录不一致或有无效引用等问题，2 表示文件或用法错误。它不执行导出中的程序，不对研究答案评分，摘要也不能证明文件由谁生成。见[运行机制与实测](../docs/研发/智能体运行机制与对照试验.md)。

<a id="short-answers"></a>

### 三组短答试跑

本机工作台专用的 `/_local/projects/R17/research/{study}/runs` 用 GET 读回最近一轮或指定的 `?run=`，用 POST 接收[操作](src/spur/research/runs/__init__.py)。`start` 共用一份清单，`preview` 返回变更摘要，`confirm` 校验摘要和版本后只重查一个组。`review` 需要单独许可，`stop` 阻止继续派工，`resume` 只接受确认零请求的预检失败。`decide` 保存人的决定，`end` 允许原件不可读时结束本轮。[数据库迁移](migrations/versions/0007_study_runs.py) · [运行与验收](../docs/研发/短答试跑验收.md)

`--accept-reports` 同时接续分组汇总。`--team-reviews` 领取研究者已授权的复查请求，启动脚本已启用两项。重新打开页面不会创建新请求。仅在专用本机合成环境运行。以下命令从 `backend` 目录执行，第一条使用隔离的测试接收端，第二条会实际请求本机 Ollama 做一次诊断和至多五次团队推理。

```powershell
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q tests/test_runs.py
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q -s tests/live_runs.py
```
