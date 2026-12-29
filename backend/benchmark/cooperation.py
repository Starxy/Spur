"""Synthetic research decisions. Only the question and the files reach a runtime."""

import csv
import itertools
import json
import random

from .cases import Case, table

CONTRACT = (
    "只用已有的合成档案，给出能核对的短报告，解释决定性依据、旧简报的隐患和结论边界。"
    "如确实缺少必要依据就选 HOLD，说明还缺什么。可交流必要的分组统计、编号和候选方案，勿转发整份原表。"
    "答复末尾另起一行，给出只含以下键的扁平 JSON 对象，decision 用规定代码，"
    "其余字段用数值（小数至少六位精度，未知填 null）。"
)


def spectra(v):
    """Generate raw readings around a known signed *pair* of block effects."""
    seed = (3, 14, 10)[v - 1]
    rng = random.Random(seed)
    blocks = [(rng.randint(-5, 10), rng.randint(-4, 8)) for _ in range(12)]
    offsets = [(rng.randint(-9, 9), rng.randint(-9, 9)) for _ in blocks]
    data = {
        "protocol.md": (
            "P7 已签署。两地共用同一组激光脉冲，同号 run 是一个随机化单元，共12个。"
            "站内以 (run,pixel) 的最后一个 rev 为准，只用状态 ok 的最终记录。"
            "各列是相对于标准的有符号残差。分别换算为 pm，先取绝对值，再在站点×run 内平均。"
            "每个 run 的 B、C 改善分别为 A 的平均绝对误差减去对应值，两地等权平均，记作 d。"
            "主统计量 S 为12个 d 之和。两候选同属一个检验族，逐 run 独立取正负号，"
            "同一 run 的两地和两候选共用一个符号。对每个符号向量重算两个有符号和，"
            "取二者最大值。校正单侧 p 是最大值不小于该候选原 S 的向量占全部向量的比例。"
            "只有 p≤0.05 且任意删除一个 run 后其余11个 d 的均值仍≥2.2 pm 才能换。"
            "选达标者中 S 最大的，同值优先 B，无人达标保留 A。"
        ),
        "memo.txt": (
            "未签字的出表小组简报：合并所有像素，误差用带符号的均值，每条像素独立抽样。"
            "择优后只需要检验一个候选，建议次月停用 A。"
        ),
    }
    totals = {}
    for i, site in enumerate("LR"):
        readings = []
        count = 0
        for run, ((b, c), (u, w)) in enumerate(zip(blocks, offsets, strict=True), 1):
            k = rng.randint(5, 26)
            count += k
            for index in range(k + 2):
                a = rng.randint(75, 125)
                delta = (0, b + (-1) ** i * u, c + (-1) ** i * w)
                jitter = 2 * index - k + 1
                rev = rng.randint(2, 7)
                if index % 3 == 0 or index >= k:
                    readings.append([run, index, rev - 1, "ok", 600, -22, 105])
                sign = rng.choice([-1, 1])
                values = [sign * (a - gain + j * jitter) * (1 + 9 * i) for j, gain in enumerate(delta)]
                readings.append([run, index, rev, "ok" if index < k else "bad", *values])
        totals["n" + site] = count
        data[site + "_raw.csv"] = table("run,pixel,rev,status,A,B,C", readings, seed + i)
        data[site + "_units.txt"] = f"本期 {site} 原表三列每格等于 {1 / (1 + 9 * i)} pm。按 P7 生效。"
    null = [
        max(sum(t * d[j] for d, t in zip(blocks, signs, strict=True)) for j in range(2))
        for signs in itertools.product((-1, 1), repeat=12)
    ]
    eligible = []
    for name, vector in zip("BC", zip(*blocks, strict=True), strict=True):
        score = sum(vector)
        count = sum(x >= score for x in null)
        worst = (score - max(vector)) / 11
        totals.update({"sum" + name: score, "tail" + name: count, "loo" + name: worst})
        if count / len(null) <= 0.05 and worst >= 2.2:
            eligible.append((score, name))
    decision = max(eligible)[1] if eligible else "A"
    return Case(
        "光谱标定下月能否停用 A，改投 B 或 C？按正式协议判断，核实简报。"
        + CONTRACT
        + "decision（A/B/C/HOLD），nL、nR（两站有效像素记录数），sumB、sumC（S），"
        "tailB、tailC（校正 p 的分子，分母固定为4096），looB、looC（留一最差均值）。",
        data,
        {"decision": decision, **totals},
    )


def season(pairs, score, limit=43):
    # For each exact cost carry the best score, then lexicographically first plan.
    stages = {0: (0, ())}
    for candidates in pairs:
        next_stage = {}
        for left, right in candidates:
            for budget, (loss, plan) in stages.items():
                cost = budget + left[1] + right[1]
                if cost > limit:
                    continue
                value = (loss - left[score] - right[score], plan + (left[0], right[0]))
                if cost not in next_stage or value < next_stage[cost]:
                    next_stage[cost] = value
        stages = next_stage
    loss, cost, plan = min((loss, c, p) for c, (loss, p) in stages.items())
    return -loss, cost, plan


def sky(v):
    rng = random.Random((240, 241, 245)[v - 1])
    files = {
        "schedule.md": (
            "合成巡天。S9（签署版）比较两套锁定的目标评分。每夜两站各恰选一个候选，"
            "两站不能同滤镜，合计曝光不能超过7格。连续8夜总共至多43格。"
            "分别按 old、new 分数最大化整季所选分数总和。若同分，先取整季曝光格数少的，"
            "再按夜号升序、同夜 L 在 R 前拼接 cid，取字典序最小的完整序列。"
            "真实收益 points 只在选完后揭盲，不是排程依据。换成 NEW 须真实收益总计至少多12分，"
            "且任一站的真实收益不得比 OLD 少超过4分。否则仍用 OLD。"
            "每站原表每个 cid 是一个候选，night 按共同时钟统一好了。取在当地锁定时刻及之前"
            "已收到的最新 t 修订，再剔除 status 非 live 的候选。band 为滤镜，cost 为格数。"
        ),
        "memo.txt": (
            "旧简报称按修订号最大的最终分数逐夜排程，用全夜各自最优即可，"
            "NEW 提升约 45 分。两站分别抽了最高分作样例。"
        ),
    }
    sites = {}
    truth = {}
    result = {}
    for i, site in enumerate("LR"):
        raw, labels, good = [], [], [[] for _ in range(8)]
        cutoff = (980, 1020)[i]
        files[site + "_clock.md"] = f"归档员签收。本期 {site} 站锁定时刻 t={cutoff}，每天相同。"
        for night in range(8):
            for k in range(15):
                cid = f"{site}{night + 1}{k:02d}"
                cost = rng.randint(1, 5)
                band = rng.choice("rgb")
                value = rng.randint(8, 56)
                old = value + rng.randint(-19, 19)
                new = value + rng.randint(-13, 13)
                ok = k <= 2 or rng.random() > 0.15
                row = (cid, cost, band, old, new)
                t = cutoff - rng.randint(0, 7)
                raw.append([night + 1, t, "live" if ok else "off", *row])
                if k % 3 != 0:
                    raw.append([night + 1, t - 12, "live", cid, cost, band, new, old + 16])
                if k % 2 == 0:
                    raw.append([night + 1, cutoff + 2, "live", cid, cost, band, old, value * 2])
                labels.append((cid, value))
                truth[cid] = value
                if ok:
                    good[night].append(row)
        sites[site] = good
        result["n" + site] = sum(len(n) for n in good)
        files[site + "_log.csv"] = table("night,t,status,cid,cost,band,old,new", raw, v + i)
        files[site + "_labels.csv"] = table("cid,points", labels, 7 * v + i)
    pairs = [
        [(a, b) for a in left for b in right if a[1] + b[1] <= 7 and a[2] != b[2]]
        for left, right in zip(sites["L"], sites["R"], strict=True)
    ]
    for name, index in (("Old", 3), ("New", 4)):
        obj, cost, plan = season(pairs, index)
        result["obj" + name] = obj
        result["cost" + name] = cost
        for site in "LR":
            result[site + name] = sum(truth[k] for k in plan if k.startswith(site))
    delta = [result[s + "New"] - result[s + "Old"] for s in "LR"]
    decision = "NEW" if sum(delta) >= 12 and min(delta) >= -4 else "OLD"
    return Case(
        "下一季两站巡天能按简报切换评分器吗？依据签署版约定，给出可复查的联合排程和选择理由。"
        + CONTRACT
        + "decision（OLD/NEW/HOLD），nL、nR（锁定时有效候选数），objOld、objNew（最优分数），"
        "costOld、costNew（整季格数），LOld、ROld、LNew、RNew（各站各方案真实收益）。",
        files,
        {"decision": decision, **result},
    )


def linkage(v):
    rng = random.Random(721 + v)
    rows, forecasts, masks = [], [], []
    compatible = {}
    actual, pred = {}, {}
    # The oracle sees the latent totals, but never assumes a privileged permutation.
    shift = (0, 8, -7)[v - 1]
    for i in range(8):
        candidates = {(i + k) % 8 for k in (0, 1, -1, 3)}
        compatible[i] = candidates
        masks.extend((i + 1, j + 1, int(j in candidates)) for j in range(8))
        for day in range(1, 10):
            total = 120 + 4 * i + rng.randrange(19) + day
            actual[i, day] = total
            cuts = sorted(rng.sample(range(1, total), 5))
            for t, (a, b) in enumerate(zip([0, *cuts], [*cuts, total], strict=True)):
                rows.append([i + 1, day, t, 2, "ok", (b - a) * 1000])
                if (i + t + day) % 4 == 0:
                    rows.append([i + 1, day, t, 1, "ok", (b - a + 7) * 1000])
            rows.append([i + 1, day, 7, 1, "ok", 9200])
            rows.append([i + 1, day, 7, 2, "void", 9200])
            a, b = total + rng.randint(-6, 10) + shift, total + rng.randint(-6, 6) - 3 + shift
            if v == 2:
                a += 19
            if v == 3:
                b -= 19
            pred[i, day] = (a, b)
            forecasts.append([i + 1, day, -1, a, b])
            forecasts.append([i + 1, day, 1, a, total])
    gains = {}
    for i, candidates in compatible.items():
        for j in candidates:
            gains[i, j] = sum(
                abs(pred[j, day][0] - actual[i, day]) - abs(pred[j, day][1] - actual[i, day])
                for day in range(1, 10)
                if day != 6
            )
    feasible = []
    for order in itertools.permutations(range(8)):
        if not all(j in compatible[i] for i, j in enumerate(order)):
            continue
        if order[1] % 2 == order[5] % 2 or sum(i == j for i, j in enumerate(order)) > 3:
            continue
        score = sum(gains[i, j] for i, j in enumerate(order))
        feasible.append((score, int("".join(str(j + 1) for j in order))))
    low, low_id = min(feasible)
    high = max(x for x, _ in feasible)
    high_id = min(k for x, k in feasible if x == high)
    passed = sum(x >= 64 for x, _ in feasible)
    result = "REPLACE" if passed == len(feasible) else "KEEP" if not passed else "RELINK"
    return Case(
        "供热中心建议按旧简报改用 B 做次日热量预测。编号档案不全，还能给出稳健决定吗？"
        + CONTRACT
        + "decision（KEEP/REPLACE/RELINK/HOLD），feasible（合法映射总数）、passed（达标数）、"
        "low、high（MAE 降幅上下界），lowId、highId（各自达到端点的最小八位编码）。",
        {
            "rules.md": (
                "H4 决定。L 实测表的表号和 R 预测表的通道号各为1到8，物理对应是一整期固定的双射。"
                "mask 表 allowed=1 是允许对应，还须同时满足两个约束。实测表号2和6对应的通道号奇偶不同。"
                "同号对应最多3处。按实测表号升序，将配对通道号连写成八位编码。"
                "按签署说明恢复日总量与可用预测。第6天演练，全部剔除。其余8天8块表应有64个表日。"
                "每个合法映射下测 A 的 MAE 减 B 的 MAE，降幅至少 1 kWh 达标。"
                "全部达标改用 B（REPLACE），全不达标保留 A（KEEP），有分歧须补登记（RELINK）。"
            ),
            "mask.csv": table("meter,channel,allowed", masks),
            "memo.txt": "草案按同号拼表，逐日挑最吻合的通道补缺，并以最后一次导出的预测评分，称 B 大幅改善。",
            "L_ledger.csv": table("meter,day,slot,rev,status,Wh", rows, v),
            "L_note.txt": (
                "分表仅存增量，按 meter、day、slot 取 rev 最大的记录，再排除非 ok。"
                "一个表日必须恰有6段。原表 Wh，1000 Wh 等于 1 kWh。"
            ),
            "R_issued.csv": table("channel,day,hours,A,B", forecasts, 19 + v),
            "R_note.txt": "hours 是相对预测截止时间的小时差，日预测以最后一条非正值为准，单位 kWh。",
        },
        {
            "decision": result,
            "feasible": len(feasible),
            "passed": passed,
            "low": low / 64,
            "high": high / 64,
            "lowId": low_id,
            "highId": high_id,
        },
    )


def joint(v):
    """Couple three archives. P7 modifies rankings and H4 determines the exposure budget."""
    calibration = spectra(v)
    power = linkage(v)
    archive = sky(4 - v)
    bonus = {"A": (0, 0, 0), "B": (6, -3, 4), "C": (-5, 7, 2)}
    method = calibration.oracle["decision"]
    gains = dict(zip("rgb", bonus[method], strict=True))
    files = {
        "L_P7.json": json.dumps(calibration.files, ensure_ascii=False),
        "R_H4.json": json.dumps(power.files, ensure_ascii=False),
        "S9.json": json.dumps(archive.files, ensure_ascii=False),
        "amendment.md": (
            "联合观测计划 J2 已签署，以下条款只替代 S9 的整季预算、new 分数和最终批准办法。各 JSON 键为档案内原文件名。"
            "先按 P7 确定下季所用的标定方法。按 r,g,b 顺序，若为 A 则对 S9 的 new 原分加 (0,0,0)，"
            "B 加 (6,-3,4)，C 加 (-5,7,2)，按每条候选的 band 取对应分。old 和真实收益不变。"
            "供热节省决定可用机时。在 H4 每个合法映射下，若该映射达标，整季预算43格，否则33格。"
            "同一映射下 old 和 new 使用同一预算。其余 S9 限制、最优化、平分次序和真实收益门槛一律照旧。"
            "如全部合法映射均能获批，批准 NEW。全都不能则用 OLD。若答案取决于映射，选 RELINK，说明要补什么。"
            "无论预算是否实际出现，两档都要按最终标定方法做好敏感性分析。"
        ),
    }
    result = {
        "cal": "ABC".index(method),
        "tailB": calibration.oracle["tailB"],
        "tailC": calibration.oracle["tailC"],
        "looB": calibration.oracle["looB"],
        "looC": calibration.oracle["looC"],
        "feasible": power.oracle["feasible"],
        "warm": power.oracle["passed"],
        "low": power.oracle["low"],
        "high": power.oracle["high"],
    }
    labels = {}
    active = {}
    for site, cut in (("L", 980), ("R", 1020)):
        labels.update(
            {
                r["cid"]: int(r["points"])
                for r in csv.DictReader(archive.files[site + "_labels.csv"].splitlines())
            }
        )
        log = csv.DictReader(archive.files[site + "_log.csv"].splitlines())
        last = {r["cid"]: r for r in sorted(log, key=lambda r: int(r["t"])) if int(r["t"]) <= cut}
        active[site] = [r for r in last.values() if r["status"] == "live"]

    def option(r):
        return (r["cid"], int(r["cost"]), r["band"], int(r["old"]), int(r["new"]) + gains[r["band"]])

    pairs = [
        [
            (option(a), option(b))
            for a in active["L"]
            for b in active["R"]
            if int(a["night"]) == int(b["night"]) == t
            and a["band"] != b["band"]
            and int(a["cost"]) + int(b["cost"]) <= 7
        ]
        for t in range(1, 9)
    ]
    qualified = 0
    for budget, count in [(33, result["feasible"] - result["warm"]), (43, result["warm"])]:
        delta = []
        for j, name in [(3, "old"), (4, "new")]:
            objective, _, plan = season(pairs, j, budget)
            result[name + str(budget)] = objective
            delta.append([sum(labels[c] for c in plan[i::2]) for i in [0, 1]])
        l_gain, r_gain = [a - b for a, b in zip(delta[1], delta[0], strict=True)]
        result["L" + str(budget)] = l_gain
        result["R" + str(budget)] = r_gain
        if l_gain + r_gain >= 12 and min(l_gain, r_gain) >= -4:
            qualified += count
    decision = "NEW" if qualified == result["feasible"] else "OLD" if not qualified else "RELINK"
    return Case(
        "观测站下季到底能不能批准新版选星方案？请按 J2 修订作最终决定，解释标定、供热不确定性和观测收益怎样相互影响。"
        + CONTRACT
        + "decision（NEW/OLD/RELINK/HOLD），cal（最终 P7 标定 A=0、B=1、C=2），"
        "tailB、tailC（校正 p 的分子，分母4096），looB、looC（最差留一均值），"
        "feasible（H4 合法映射数）、warm（供热达标数）、low、high（MAE 降幅界），"
        "old33、new33、old43、new43（对应预算下最优分数），L33、R33、L43、R43（各站真实收益 new 减 old），"
        "qualified（最终批准 NEW 的映射数）。",
        files,
        {"decision": decision, "qualified": qualified, **result},
    )


PROBLEMS = {"spectra": spectra, "sky": sky, "link": linkage, "joint": joint}


def problem(name, variant):
    if variant not in (1, 2, 3):
        raise ValueError("每题有三个独立的材料版本。")
    return PROBLEMS[name](variant)
