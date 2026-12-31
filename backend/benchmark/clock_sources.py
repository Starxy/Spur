"""Fixed evaluation inputs for the offline benchmark only."""

import json

PAPERS = [
    (
        "P1",
        "Argentieri MA",
        2024,
        "Nature Medicine",
        "39117878",
        "10.1038/s41591-024-03164-7",
        "Proteomic aging clock predicts mortality and risk of common age-related diseases in diverse populations",
    ),
    (
        "P2",
        "You G",
        2026,
        "Metabolism",
        "41371334",
        "10.1016/j.metabol.2025.156467",
        "Metabolomic aging clock predicts risk of different cardiovascular diseases in the UK Biobank",
    ),
    (
        "P3",
        "Du J",
        2025,
        "medRxiv",
        "40799968",
        "10.1101/2025.08.01.25332841",
        "Multi-omics integration predicts 17 disease incidences in the UK Biobank",
    ),
    (
        "P4",
        "Du J",
        2026,
        "Nature Communications",
        "42106324",
        "10.1038/s41467-026-73017-z",
        "Multi-omics integration predicts the incidence of 17 diseases in the UK Biobank",
    ),
    (
        "P5",
        "Mostafaei S",
        2026,
        "Alzheimer's & Dementia",
        "42805938",
        "10.1002/alz.71869",
        "Integrative prediction of Alzheimer's disease and related dementias using multi-omics aging clocks and genetic data",
    ),
]

INVENTORY = """# 数据资源核对单

公开目录可供查字段和申请条件。UK Biobank 的项目资格、版本、测量批次与允许导出的内容须另查。
参考 https://www.ukbiobank.ac.uk/use-our-data/research-analysis-platform/
目录里有资源不能说明本课题已获准，也不能说明各项测量覆盖同一批人。

《终点覆盖》仅模拟资源管理员返回的汇总。数字与标签完全合成，不能代入真实规模判断。
每一行是一种假想的五年新发终点，基线人群相同。不同终点可涉及同一个人。
pool 为基线人数，a 为有蛋白测量的人数，b 为有代谢测量的人数，both 为两项测量都有的人数。
eligible 从 both 中去除基线已有相应结局或不符合该终点随访要求的人。events 是其中至少一次出现该终点的人数。
所有数字按人去重。空白为未知，0 为已知没有。检查各行逻辑，存在冲突时保留原数，找负责人查定义。

没有逐人对应表、常规指标完整率、测量时间清单、分割后事件数、失访或竞争事件记录。
实际建模前需核对这些缺口。先判断能提出什么样的试验，哪些问题只能等待补数。
"""

COUNTS = """endpoint,pool,a,b,both,eligible,events
心血管,12000,7200,9000,6100,5300,362
代谢,12000,7200,9000,6100,4600,415
肾脏,12000,7200,9000,6100,5720,
呼吸,12000,7200,9000,6100,6210,184
神经,12000,7200,9000,6100,5200,58
肌骨,12000,7200,9000,6100,5010,251
消化,12000,7200,9000,6100,5130,173
血液,12000,7200,9000,6100,5440,0
感觉系统,12000,7200,9000,6100,4980,110
"""


def bibliography():
    records = [
        {
            "id": key,
            "author": [{"literal": author + " et al."}],
            "issued": {"date-parts": [[year]]},
            "container-title": journal,
            "PMID": pmid,
            "DOI": doi,
            "title": title,
            "URL": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        }
        for key, author, year, journal, pmid, doi, title in PAPERS
    ]
    return json.dumps(records, ensure_ascii=False, indent=2)
