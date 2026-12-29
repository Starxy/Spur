# 文件选择

运行脚本的目录应包含 inputs 和 outputs。若有权限，使用 run_python，name 为 scripts/compare.py，skill_id 为本技能版本。外部可在同样目录执行 python path/to/compare.py。

默认读取 inputs 中唯一的两份 txt、md、csv、tsv、tex 或 rst 文本，按去掉 Spur 版本前缀后的名称排序。要指定版本和方向，可用 write_output 写 outputs/versions.json，填写实际文件名，例如 {"before":"方案 v1.md","after":"方案 v2.md"}。有同名版本时改用含版本号的完整文件名。

脚本输出 outputs/revisions.txt，含两行上下文。@@ -a,b +c,d @@ 表示旧文从 a 行起 b 行，新文从 c 行起 d 行。只有换行符或文末换行不同，原件摘要仍不同。输出无法代表表格语义或段落搬移，长文请按章节比对。
