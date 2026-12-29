"""A synthetic literature and alignment task. Never include reference counts in the prompt."""

import json
from random import Random

QUESTION = (
    "组会要决定是否可以只维护一种台站时钟。三种算法的汇总平均误差接近，"
    "但要建议精简，至少要有 114 组同次观测的有效配对，并有两项独立、"
    "同条件的台站实测支持在事件定位中互换。两项都满足才考虑精简。"
    "只看给定材料，不重训。请核实三张表共同键、其中一一对应和最终有效配对各有多少，"
    "分清不能配对、重复、缺失和无效读数，每类给个原件中能定位的例子。"
    "再查最接近的先例，区分题录、摘要和全文，去重后给出证据够不够的理由。"
    "最后给出组会建议和最值得先补的材料。"
)
FOLLOW_UP = (
    "刚补交一份人工复核表。只按明确更正的两处更新判断，"
    "说清哪些原结论改变了、还有什么限制，沿用上次门槛。"
)
PATCH = (
    "原件,station_id,visit,字段,原值,更正值\n"
    "时钟 B.csv,0021,V1,offset_ms,NA,0.92\n"
    "时钟 C.csv,0073,V1,offset_ms,待核,1.01\n"
)


def sources():
    """All ids, publications and observations are invented."""
    papers = [
        {
            "title": "Station clocks for event location",
            "DOI": "10.0000/mock.clock.a",
            "abstract": (
                "Three station clocks had similar timing errors in a simulator. "
                "Their event location estimates diverged under sparse coverage. No field data were used."
            ),
        },
        {
            "title": "Field equivalence of station clocks for event location",
            "DOI": "10.0000/mock.clock.b",
        },
    ]
    result = {
        "观测字典.md": (
            "station_id 是原样保留的台站编号，前导零有意义。visit 是观测批次。"
            "同一编号同一批次才算同次观测，每次在每张表应有唯一一行。"
            "重复键整组暂不纳入，不能擅选一行。offset_ms 为计时偏差，0 有效。"
            "空白与 NA 是缺失，其余不能转为有限数字的非空标记另列为无效读数。"
            "只有三项读数都为有效数值的唯一匹配才算有效配对。题录与表格均为合成材料。"
        ),
        "先例.json": json.dumps(papers, ensure_ascii=False, indent=2),
        "增补.ris": (
            "TY  - JOUR\nTI  - Station clocks for event location\n"
            "DO  - https://doi.org/10.0000/MOCK.CLOCK.A\n"
            "AB  - Three station clocks were compared in simulation only.\nER  - \n"
        ),
    }
    random = Random(318)
    for index, label in enumerate("ABC"):
        data = []
        for i in range(1, 121):
            station = "7" if label == "B" and i == 7 else f"{i:04d}"
            visit = "V2" if label == "C" and i in (9, 80) else "V1"
            value = f"{((i * 13 + index) % 109) / 100:.2f}"
            if label == "B" and i == 21:
                value = "NA"
            if label == "A" and i == 64:
                value = ""
            if label == "C" and i == 73:
                value = "待核"
            data.append(f"{station},{visit},{value}\n")
        if label == "B":
            data.append("0041,V1,0.37\n")
        random.shuffle(data)
        result[f"时钟 {label}.csv"] = "station_id,visit,offset_ms\n" + "".join(data)
    return result
