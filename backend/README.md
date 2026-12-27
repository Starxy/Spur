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

## 对合成 R17 发起一次受限诊断

仅限主责学生本人登记的三个合成版本。先在原任务地址确认 C1 有异常。把回执中的任务号放入 `$taskId`，把任务中的 `inputs.log` 放入 `$logRev`。第一条命令预置该任务的本地演示授权，允许数据角色在一小时内查看必要计数、前 32 个缺项和下列闭区间内的日志行。重复运行不能扩大范围或恢复撤权。第二条才会尝试一次推理。

```powershell
python -m spur.diagnose grant $taskId --log-rev $logRev --first 3 --last 3
python -m spur.diagnose run $taskId
```

当前只接已核对摘要的本地 Ollama 模型 `qwen3.5:9b-q4_K_M`。不拉取模型、不配置凭据。缺合格执行端时保留 C1 并显示 `diagnosis_executor`。没有合格的日志行时显示 `diagnosis_fragment`。有候选时状态为 `Review`。断线或回执不明时显示 `Reconcile`，按原操作号人工核实，不重新发送。详见[边界与实测](../docs/研发/M1-03验收.md)。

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

本机工作台的 `/_local/projects/R17/research/{study}/inquiries` 由[课题路由](src/spur/research/api.py)提供。研究问题来自当前看板。原件使用独立的 `research` 类型，不能填入覆盖核查的三个输入槽。普通 API 不提供这些原件的下载入口。

| 请求 | 生效条件与结果 |
| --- | --- |
| `POST`，`action=start` | [提交字段](src/spur/research/inquiries/__init__.py)包括 32 位十六进制操作编号、看板版本、`consent=local_inquiry_9` 和材料清单。每份材料提供 `name`、`text`，或用 `parent` 指向同课题旧轮并引用该轮的 `rev`。原件、成员快照和首个请求在一次事务中保存 |
| `GET`，可选 `?run={id}` | 当前轮与最近 20 次记录的索引。明确编号可重开更早记录。读取不会调用模型 |
| `GET /{run}/sources/{source}` | 按轮次核对原件、权限和完整性后返回对应文件的版本和正文。文件标识如 `M1` 仅在本轮内有意义 |
| `POST`，`action=stop` 或 `resume` | 停止后不再派工。只有预检未通过且明确未发出请求时，才可带原 `operationId` 继续。请求结果未知时保留凭据，不自动重发 |

[后台执行器](src/spur/research/inquiries/worker.py)由 `--team-reviews` 启用。每步先检查授权，再领取一次模型调用。提交结果时再次检查并复算之前的工具结果。[材料与步骤迁移](migrations/versions/0008_inquiries.py) · [工具](src/spur/research/inquiries/tools.py) · [复验与限制](../docs/研发/团队研究验收.md)

在 `backend` 目录运行。第一条使用隔离测试接收端。第二条使用独立测试库和真实本机 Ollama，发送合成材料，打印步骤和回执。两条命令均不修改现有工作台的课题。

```powershell
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q tests/test_inquiries.py
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q -s tests/live_inquiries.py
```

<a id="short-answers"></a>

### 三组短答试跑

本机工作台专用的 `/_local/projects/R17/research/{study}/runs` 用 GET 读回最近一轮或指定的 `?run=`，用 POST 接收[操作](src/spur/research/runs/__init__.py)。`start` 共用一份清单，`preview` 返回变更摘要，`confirm` 校验摘要和版本后只重查一个组。`review` 需要单独许可，`stop` 阻止继续派工，`resume` 只接受确认零请求的预检失败。`decide` 保存人的决定，`end` 允许原件不可读时结束本轮。[数据库迁移](migrations/versions/0007_study_runs.py) · [运行与验收](../docs/研发/短答试跑验收.md)

`--accept-reports` 同时接续分组汇总。`--team-reviews` 领取研究者已授权的复查请求，启动脚本已启用两项。重新打开页面不会创建新请求。仅在专用本机合成环境运行。以下命令从 `backend` 目录执行，第一条使用隔离的测试接收端，第二条会实际请求本机 Ollama 做一次诊断和至多五次团队推理。

```powershell
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q tests/test_runs.py
uv run --isolated --frozen --python 3.12 python scripts/run_tests.py -q -s tests/live_runs.py
```
