# 比较两版稿件

在工作目录的 inputs 中放入要比对的两份文本，支持 txt、md、csv、tsv、tex 和 rst。在 outputs/versions.json 中写入实际文件名，例如 `{"before":"方案 v1.md","after":"方案 v2.md"}`，存在同名版本时写完整文件名。

从工作目录调用 scripts/compare.py。检查 outputs/revisions.txt 中的差异及其前后两行。`@@ -a,b +c,d @@` 表示旧文从 a 行起 b 行，新文从 c 行起 d 行。另查换行符、段落搬移和表格语义，不能仅靠行差异判断结论有无变化。
