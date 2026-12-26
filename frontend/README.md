# M1-05 只读任务客户端

`task-reader.mts` 的 `createTaskReader(fetch)` 返回一个只有当前快照的读取器。未来 React 页面可用 `useSyncExternalStore(reader.subscribe, reader.getSnapshot)` 订阅。用 `reader.load({ projectId, taskId, bearer })` 打开或刷新，身份、课题或任务改变时以新上下文调用同一方法。退出、收到撤权通知或卸载时调用 `reader.clear()`。凭据由调用方在每次读取时传入，不写入快照、URL 或持久存储。

每次读取先清空内容并撤销旧请求，仅向同源的任务路径发送一次 GET。401、403、404 返回不含旧内容的 `denied`，其他请求失败为 `error`。只有 `loaded` 快照携带任务。`Reconcile` 和 `waitingFor` 用于呈现待核实，客户端不会据此发起动作。

`coverage` 保留服务端返回的 C1，缺失时为空。`candidateAvailable` 只标明本次可见的候选。`reportAvailable` 要求已交付且有正式结果，客户端不解析 R1 内部字段。当前合成测试覆盖 `report: null`，正式报告的正例待 M1-04 契约稳定后补充。

测试沿用 [R17 合成样例](../docs/examples/r17/README.md) 和[任务 GET 契约](../docs/contracts/m1-01.openapi.yaml)。模拟 HTTP 接收端检查请求路径、方法与身份，公开状态订阅检查切换、撤权和请求竞态。测试不需要服务、数据库或模型，不覆盖浏览器交互。

在仓库根目录使用已有的 Node 24 运行 `node --test --test-timeout=5000 frontend/task-reader.test.mts`。Node 运行时只剥离 TypeScript 类型语法，不进行静态类型检查。
