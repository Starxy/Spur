---
name: office-delivery
description: "根据获准材料整理可继续编辑的 Word 报告或 Excel 工作簿。适合会议纪要、说明文稿、汇总表和任务清单，需要保留文本编号、列名与数值类型时使用。"
metadata:
  display-name: "可编辑的文稿与表格"
---

# 可编辑的文稿与表格

按用户要求决定交付格式。只要求正文、CSV 或 Markdown 时直接按所需格式交回。先用 read_material 核对原件版本、字段、单位和生效的更正。文档图形与公式缓存不能替代原始证据。

1. Word 采用 [报告样例](assets/report.json) 和 [内容取舍](references/report.md)。Excel 采用 [工作簿样例](assets/book.json) 和 [字段规则](references/cells.md)。每个文件用 write_output 单独写一份 UTF-8 JSON 配置，如 report.json。标题、结论和数据均换成实际内容。
2. 检查 [scripts/build.py](scripts/build.py) 和 [scripts/parts.py](scripts/parts.py)。有 Python 权限时，run_python 传当前技能 id、name 为 scripts/build.py、argv 如 ["--config","report.json"]，并给本次操作一个新 request_id。也可从工作区根目录运行 python path/to/build.py --config report.json。配置优先取 outputs，其次取唯一同名输入。结果仅写入 outputs，重建同名草稿须先核对版本并加 --replace。
3. 核对运行回执，再用 read_output 按实际文件名回读正文或逐格内容。确认表头、首尾行、空白、金额与编号，按用户所需列明附件。没有运行权限时，先交可复制内容，并说明文件尚未生成。

仅适合新建普通文档。保留原件中的修订、复杂版式、图表、公式或宏超出这个脚本的能力。
