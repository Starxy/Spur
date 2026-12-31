# 题录版本与独立证据

保留题录库名、导出日期、原始文件与记录号。用规范化 DOI 找候选重复项，核对题名、作者、年份、预印本和正式出版之间的对应关系。另查勘误、撤稿与补充材料。没有 DOI 时按字段组合核查。相同题名不足以直接合并。

在含 inputs 和 outputs 的目录运行 scripts/doi_audit.py。它读取 inputs 中的 UTF-8 CSL JSON 与 RIS 文件。检查 outputs/doi-audit.json 的 skipped、warnings、missing_doi 和冲突记录，再根据记录序号或 RIS 起始行回到原件。保留摘要不同的版本及变化位置。

最后按独立队列、数据集或实验整理证据。一项研究的多次发表只计一次独立来源，同一篇文章内的多个实验也要核查是否共用对照与样本。
