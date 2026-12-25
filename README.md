# Spur

Spur 是面向课题组的科研多智能体系统。第一版从接手一个在研课题开始。导师提出问题和限制，系统组织文献、数据与代码核查，根据新证据安排下一步，并把需要人工决定的事项交回研究人员。

**当前阶段为开发准备。** 仓库已收录需求、架构、调研资料和两套可运行的研究原型。产品的后端、工作台、真实模型和计算服务尚待实现。

## 从哪里开始

| 目的 | 入口 |
| --- | --- |
| 确认第一版做什么 | [V1 需求拆分与技术选型](docs/baseline/科研多智能体系统%20V1%20需求拆分与技术选型.md) · [八个模块](docs/baseline/科研多智能体系统%20V1%20需求拆分与技术选型.md#modules) · [验收测试](docs/baseline/科研多智能体系统%20V1%20需求拆分与技术选型.md#acceptance) |
| 开始第一项开发 | [让系统接手一个已有课题](docs/DEVELOPMENT.md) |
| 理解导师的目标 | [如何用多智能体加快科研进展](docs/baseline/如何用多智能体加快科研进展.md) · [导师需求与架构差距](docs/baseline/导师科研需求与现有架构差距评审.docx) |
| 向课题组介绍方案 | [AI 科研智能体导师汇报](docs/baseline/AI科研智能体-导师汇报.pptx) |

## 在本机复跑

在仓库根目录使用 Python 3.12 或更高版本。以下命令仅使用标准库和合成数据，无需模型密钥或外部服务。

```sh
python -X utf8 tools/check.py
```

检查会核对 13 份基准资料、两个解压目录和原包的内容，运行 97 项架构测试和 90 项规划测试，再回放交接与两种研究结果。若本机保存了源码快照，还会逐份核对引用文件。缺少该快照时，其余检查仍可运行。

想先看系统如何根据证据改变计划，可以运行同一个问题的两组输入。

```sh
python -X utf8 references/research-planner/run.py --case main --critic
python -X utf8 references/research-planner/run.py --case offset --critic
```

前七轮的汇总结果相同。第八轮，第一组发现甲、乙两个来源内部都没有变化，第二组发现甲下降 3、乙上升 1。后者需要先查各来源的记录条件。也可以在浏览器中打开[自主科研规划与假设推演](docs/baseline/自主科研规划与假设推演.html)查看过程。

## 按问题查资料

| 问题 | 可阅读的报告 | 可查找或运行的材料 |
| --- | --- | --- |
| 已有项目怎样接入模型、编排任务、管理上下文与工具？ | [科研智能体架构走查](docs/baseline/科研智能体架构走查.docx) | [离线架构检索](docs/baseline/科研智能体架构检索.html) · [项目与源码索引](docs/baseline/科研智能体项目与源码索引.md) |
| 八个模块怎样协作？哪些能力适合复用？ | [课题组架构与复用方案](docs/baseline/课题组科研智能体架构与复用方案.docx) | [模块与调用图](docs/baseline/科研智能体模块与调用图.html) · [架构验证包](docs/baseline/科研智能体架构验证包.zip) · [解压源码](references/research-demo/README.md) |
| 怎样提出假设、主动反驳并修订计划？ | [架构二版与自主研究推演](docs/baseline/科研智能体架构二版与自主研究推演.docx) | [推演工具](docs/baseline/自主科研规划与假设推演.html) · [规划参考实现](docs/baseline/自主科研规划参考实现.zip) · [解压源码](references/research-planner/README.md) |

**版本关系**　“架构二版”是方案的第二次迭代。产品首版的范围、技术选型和开发顺序以 V1 文档为准。早期报告与原型保留了设计依据和已知局限。

## 仓库约定

- `docs/baseline/` 保存 2026-12-25 的 13 份原件及[校验清单](docs/baseline/SHA256SUMS.txt)。为保持文档间链接有效，原件保留同一目录和原文件名。
- `docs/DEVELOPMENT.md` 记录建议的开发顺序、验收场景和代码参考位置。后续设计变更可在 `docs/` 下继续记录。
- `references/` 包含原型、[复核记录](references/README.md)和[上游文件清单](references/upstream.tsv)。产品实现与参考原型分开维护。
- `local/` 是本机资料区，已由 Git 忽略。本机索引位于 `local/README.md`，包含需求原文、历史问答、截图、科研书签和引用源码快照。克隆仓库不会带出这些文件。
- `tools/check.py` 用于复查资料与原型。运行结果只反映现有原型的行为，真实模型和计算作业需要在产品开发阶段另行验证。
