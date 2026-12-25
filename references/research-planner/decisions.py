"""把本轮观察变成带来源的候选判断，不写入导师决定。定性语句由显式规则生成。"""

from challenges import applicable
from planner import put, shortlist


def num(x):
    return f"{x:.4f}".rstrip("0").rstrip(".") if isinstance(x, (int, float)) else str(x)


def sign(x):
    return ("+" if x > 0 else "") + num(x)


def result(s, k, val, ev, p):
    g = p["threshold"]
    f = s["flags"]
    h = s["h"]
    if k == "prior":
        prior = val["known"]
        if prior:
            fact = "、".join(prior) + " 已报告相关临床结局预测。"
            if val.get("dynamic"):
                fact += "、".join(val["dynamic"]) + " 已探讨动态机制建模。"
            fact += "L3 与 L4 对照对象不同。"
            change = "删去宽泛首创说法，改查具体任务、显式结构与证据范围的差异。"
            put(
                s,
                "N",
                "已收窄",
                "已有相关预测先例，特定方法新意仍需核实。",
                ev,
                "在拟议问题和条件下，显式结构的特定贡献是否已有先例？",
            )
        else:
            fact = "登记的材料中没有确认的预测先例。"
            change = "保留新意未核实状态，缺命中不能证明首创。"
            put(s, "N", "未核实", change, ev)
        return fact, change, "D1 和 D2 都只核到目录层。没有实际数据验收记录，真实数据支线保持等待。"
    if k == "review_scope":
        fact = f"批 X 有 {val['n']} 个唯一对象，与排除清单无重叠。"
        change = f"固定主指标 MAE，预设差值门槛 {num(g)}，以简单基线为准。"
        put(s, "P", "可检验", fact + change, ev)
        return fact, change, "对象编号检查不能证明记录真实独立。其余条件来自合成声明。"
    if k == "compare":
        v = val["mae"]
        w = val["delta"]["weak"]
        z = val["delta"]["simple"]
        f.update(delta_x=z, pass_local=z >= g)
        fact = f"批 X 的弱对照、简单基线、候选误差依次为 {num(v['weak'])}、{num(v['simple'])}、{num(v['full'])}。相对简单基线的差值为 {sign(z)}。"
        if z >= g:
            status = "首批达到门槛"
            change = "保留批 X 的总体改善，新增来源核查和等条件结构对照。"
        else:
            status = "首批未达门槛"
            change = (
                "相对弱对照有改善，但" if w > 0 else ""
            ) + "相对指定基线未达门槛。停止自动扩大，交回原差值。"
        put(s, "P", status, fact, ev)
        return fact, change, "这只回答整体预测表现，不能说明收益来自特定结构。"
    if k == "slices":
        deltas = {a: b["delta"]["simple"] for a, b in val.items()}
        flip = min(deltas.values()) < 0 < max(deltas.values())
        f.update(opposite=flip)
        fact = (
            "各来源的差值为"
            + "、".join(f"{a} {sign(z)}（{val[a]['n']} 条）" for a, z in deltas.items())
            + "。"
        )
        if flip:
            change = "收窄为首批加权平均改善。新建 M，预先记录“来源构成变化可解释批间差异”的猜想。"
            put(s, "P", "仅总体达标", fact, ev)
            put(
                s,
                "M",
                "待检验",
                "不同来源的方向相反。冻结批 X 各来源差值，等候批 Y。",
                ev,
                "仅改变来源权重能否在演示容差内重现批 Y 差值？",
                "构成解释",
            )
        else:
            change = "保留已观察来源的差值。" + (
                "只有一个来源，不能评价来源间差异。"
                if len(deltas) == 1
                else "没有观察到正负方向翻转，仍需保留批次验证。"
            )
            put(s, "P", "首批已分层", fact, ev)
        return fact, change, "分组诊断不能自动生成已确认的亚组结论。"
    if k == "control":
        z = val["delta"]["neutral"]
        f["pass_control"] = z >= g
        fact = f"结构对照误差 {num(val['mae']['neutral'])}，候选误差 {num(val['mae']['full'])}。差值 {sign(z)}，门槛 {num(g)}。"
        change = (
            "保留合成条件下的结构增益，机制问题仍待证。"
            if z >= g
            else "结构增益未到约定幅度。撤回“已证明由结构带来”的表述，保留总体比较。"
        )
        put(s, "S", "对照达标" if z >= g else "对照未达门槛", fact, ev)
        return fact, change, "等条件性仅按输入声明核对。没有真实模型或机制证据。"
    if k == "external":
        z = val["overall"]["delta"]["simple"]
        f.update(delta_y=z, pass_external=z >= g)
        fact = f"批 Y 有 {val['overall']['n']} 条，简单基线误差 {num(val['overall']['mae']['simple'])}，候选误差 {num(val['overall']['mae']['full'])}。差值 {sign(z)}。"
        put(s, "X", "保留批达标" if z >= g else "保留批未达门槛", fact, ev)
        if z >= g:
            change = "记录第二批达到门槛，只限当前两批。"
        else:
            change = "暂停扩大建议，保留批 X 的原范围，撤回跨批稳定的表述。"
        if f.get("opposite") or z < g:
            if "M" not in h:
                put(
                    s,
                    "M",
                    "探索性待查",
                    "批间差异在读完 Y 后提出，不能称为事前假设。",
                    ev,
                    "来源权重能否解释两批差异？",
                    "构成解释",
                )
            change += "现在已具备材料，新增一次权重核算。"
        return fact, change, "若依据本批修改方案，需要另一批未参与选择的材料。"
    if k == "mix":
        if "unseen" in val:
            fact = "新来源 " + "、".join(val["unseen"]) + " 缺少首批参照。"
            change = "保留全样本记录，停止构成推算，不删除新来源来制造可比性。"
            put(s, "M", "不可估", fact, ev)
            return fact, change, "需另行核实来源可比性。"
        z = val["residual"]
        ok = abs(z) <= p["tolerance"]
        fact = f"按 Y 的构成加权，预计差值 {sign(val['expected'])}，实测 {sign(val['observed'])}，余差 {sign(z)}。"
        if ok:
            change = "构成解释与当前算术结果相容。先核查目标总体的构成和适用范围。"
        else:
            change = "仅改变来源权重不足以重现结果。保留来源内部变化和测量差异等解释。"
        put(s, "M", "与观察相容" if ok else "单独解释不足", fact, ev)
        f.update(mix_ok=ok)
        if applicable(s):
            put(
                s,
                "D",
                "探索性待查",
                "已知的来源比例不足以重现差值。先定位哪些来源出现下降。",
                ev,
                "来源内部下降仅集中在一个来源，还是多个来源同时下降？",
                "下降分布",
            )
            change += " 提出 D，先比较各反方提案。"
        return fact, change, "同一份批 Y 的再分析只用于解释，不能算成第三批独立验证。"
    if k == "contrast":
        remain = val["shapes"]
        status = "待补充解释" if not remain else ("尚有多种" if len(remain) > 1 else "已定位现象")
        detail = "、".join(f"{a} {sign(z)}" for a, z in val["detail"].items())
        fact = (
            "分来源差值的变化为" + detail + "。" if detail else "已核对是否有来源下降。"
        ) + f"在 {val['index_before']} 种预设模式中剩 {len(remain)} 种。"
        change = "仅定位差异，不将变化归因于某个机制。" + (
            "申请独立材料评估。" if len(remain) == 1 else "需要补充能区分解释的资料。"
        )
        put(s, "D", status, fact, ev)
        return fact, change, "事后探索，未产生新样本。停止自动扩展，交负责人决定目标。"
    if k == "probe_new":
        detail = "、".join(f"{name} {sign(v)}" for name, v in val["detail"].items())
        fact = "来源内的差值变化为" + detail + "。"
        if not val["patterns"]:
            found = "现有解释不足"
            change = "观察落在已列方向模式之外，退回补充解释。不能强选最接近的一项。"
        elif val["stable"]:
            found = "本批未见超容差变化"
            change = "在当前两批内，各来源差值的变化都没有超出容差。保留范围限制。"
        else:
            found = "存在组内变化"
            change = (
                "观察到方向相反的变化，总体相等不能推出组内稳定。先追查各来源的记录条件。"
                if val["offset"]
                else "存在来源内部变化，须先检查记录条件。"
            )
        put(s, "Q1", found, fact + change, ev)
        return fact, change, "事后核查只比较变动方向，不验证提案文字、具体变化幅度或任何机制。"
    raise ValueError(k)


def brief(s, p):
    """只给行动建议。独立的真实导师决定由 A 记录。"""
    menu = shortlist(s, p)
    allowed = [a for a in menu if not a["blocked"]]
    obstacles = [a for a in menu if a["blocked"] and a["id"] not in ("causal", "expand")]
    f = s["flags"]
    claims = s["h"]
    if s["stopped"]:
        action = "已按模拟导师决定停止"
        reason = "等待明确的新委托。"
        next_step = "保存既有材料，不再派发。"
    elif s["review_freeze"]:
        action = "等待独立复审"
        reason = "两次复算不一致，相关推断冻结。"
        next_step = "从原记录重算并查明分歧来源。"
    elif allowed:
        a = allowed[0]
        action = "继续获准的检查"
        reason = a["why"]
        next_step = a["title"]
    elif obstacles and not (
        f.get("pass_external") is False and {a["id"] for a in obstacles} == {"control"}
    ):
        action = "等待条件满足"
        reason = "，".join(a["title"] + "需处理“" + a["blocked"] + "”" for a in obstacles)
        next_step = "补足材料或按原范围恢复授权后重查。未解决前不宣称完整验证。"
    elif f.get("pass_local") is False:
        action = "建议暂缓扩大"
        reason = claims["P"]["reason"]
        next_step = "先判断当前差距是否值得更换问题或停止，不能临时更换主要指标。"
    elif f.get("pass_external") is False:
        action = "建议暂缓扩大"
        reason = claims["X"]["reason"] + (" " + claims["M"]["reason"] if "M" in claims else "")
        if f.get("mix_ok") is True:
            next_step = "请导师明确目标总体。若收窄范围，用未参与本轮选择的新材料重新验证。"
        elif f.get("mix_ok") is False:
            if "contrast" in s["done"]:
                reason += " " + claims["D"]["reason"]
            next_step = "优先核查来源内部差异及记录条件，暂不把变化归因于构成。"
        else:
            next_step = "先核实新来源能否和既有记录比较。"
    elif f.get("pass_external"):
        if f.get("pass_control") and not f.get("opposite"):
            action = "可提请独立验证"
            reason = claims["X"]["reason"] + " " + claims["S"]["reason"]
            next_step = "仅建议审核新的验证投入。尚无机制识别依据。"
        else:
            action = "仅保留有限预测主张"
            reason = claims["X"]["reason"] + " " + claims["S"]["reason"]
            next_step = "先明确适用范围和预测成果的价值，不声称机制成立。"
    else:
        action = "需导师确认"
        reason = "可用证据不足。"
        next_step = "说明当前缺口。"
    if "probe_new" in s["done"] and action in (
        "建议暂缓扩大",
        "仅保留有限预测主张",
        "可提请独立验证",
    ):
        extra = s["done"]["probe_new"]["report"]
        reason += " " + claims["Q1"]["reason"]
        if not extra["patterns"]:
            next_step = "重新列出可区分的解释，不把未覆盖情形归入原假设。"
        elif not extra["stable"]:
            next_step = "先查来源内的记录条件与差异，不能将变化仅归于占比。"
    if action == "建议暂缓扩大" and obstacles:
        reason += " 同时，结构对照仍待补充，不能据此进行结构归因。"
    if (
        not allowed
        and not s["stopped"]
        and s["count"] < p["min_rounds"]
        and not obstacles
        and not s["review_freeze"]
    ):
        action = "有效轮数不足，提请审议"
        next_step = "没有可改变判断的新检查。请决定调整问题或停止，不重复执行来凑轮数。"
    return {
        "action": action,
        "reason": reason,
        "next": next_step,
        "rounds": s["count"],
        "min_rounds": p["min_rounds"],
        "enough": s["count"] >= p["min_rounds"],
        "remaining": p["budget"] - s["spent"],
        "pending": obstacles,
        "next_id": (allowed[0]["id"] if allowed else None),
        "scope": "科研软件演示。任何方向变更、扩大投入和正式结论需要负责人确认。",
    }
