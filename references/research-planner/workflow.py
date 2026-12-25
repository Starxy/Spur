"""单机科研决策原型。外部服务、模型、真实身份、付费作业均未接入。"""

import hashlib
import json
import sqlite3
from copy import deepcopy
from pathlib import Path

import inquiry
from analysis_tools import audit_input, by_action, equivalent
from challenges import competition, perform
from decisions import brief, result
from planner import ACTORS, OPS, initial, shortlist, validate_policy

ROOT = Path(__file__).resolve().parent


def wire(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(v):
    return hashlib.sha256(wire(v).encode()).hexdigest()


def sources():
    return json.loads((ROOT / "sources.json").read_text("utf-8-sig"))


class Conflict(ValueError):
    pass


def proposal_packet(s, p):
    """给提案角色的只读视图。不带任何未来结果、姓名或密钥。"""
    return {
        "hypotheses": deepcopy(s["h"]),
        "facts": deepcopy(s["done"]),
        "options": shortlist(s, p),
        "limit": p["budget"] - s["spent"],
        "rounds": s["count"],
    }


def validate_proposal(packet, v):
    """模型输出可以建议一项待查事项，不能越过硬限制。新增未知工具只留待人工评估。"""
    if type(v) is not dict or set(v) != {
        "candidate",
        "version",
        "uses",
        "alternative",
        "if_positive",
        "if_negative",
        "if_unknown",
    }:
        raise Conflict("提案字段不完整或含越权字段")
    for k in ("candidate", "alternative", "if_positive", "if_negative", "if_unknown"):
        if type(v[k]) is not str or not v[k].strip() or len(v[k]) > 800:
            raise Conflict("文本提案不完整")
    if len({v[x].strip() for x in ("if_positive", "if_negative", "if_unknown")}) != 3:
        raise Conflict("三条行动没有区分")
    pick = next((a for a in packet["options"] if a["id"] == v["candidate"]), None)
    if pick is None or pick["blocked"]:
        raise Conflict("候选不存在或未获准")
    h = packet["hypotheses"][pick["focus"]]
    if type(v["version"]) is not int or h["version"] != v["version"]:
        raise Conflict("假设版本过期")
    ids = {d["ref"] for d in packet["facts"].values()}
    if (
        type(v["uses"]) is not list
        or any(type(j) is not str or j not in ids for j in v["uses"])
        or len(set(v["uses"])) != len(v["uses"])
    ):
        raise Conflict("提案含未知证据")
    if ids and not v["uses"]:
        raise Conflict("已有记录但未说明依据")
    if not set(h["basis"]) <= set(v["uses"]):
        raise Conflict("提案忽略该版假设已记录的依据")
    return {"advisory_only": True, "target": pick["id"], "review_copy": deepcopy(v)}


def dispatch_input(k, data, cards):
    """逻辑材料白名单。进程内字段裁剪不等价于生产环境的访问隔离。"""
    if k == "prior":
        return {"sources": cards}
    ds = data["declarations"]

    def subset(rows, fields):
        return (
            [{x: r.get(x) for x in fields} if isinstance(r, dict) else {} for r in rows]
            if isinstance(rows, list)
            else None
        )

    shared = ("key", "unit", "origin", "observed")
    allcols = shared + ("weak", "simple", "full")
    if k == "review_scope":
        return {
            "train_units": data["train_units"],
            "local": subset(data["local"], allcols),
            "declarations": {
                i: ds.get(i) for i in ("fixed_before_scores", "same_predictions_task")
            },
        }
    if k == "compare":
        return {"local": subset(data["local"], allcols)}
    if k == "slices":
        return {"local": subset(data["local"], shared + ("full", "simple"))}
    if k == "control":
        return {
            "local": subset(data["local"], shared + ("full", "neutral")),
            "train_units": data["train_units"],
            "declarations": {i: ds.get(i) for i in ("matched_information", "matched_complexity")},
        }
    if k == "external":
        return {
            "local": subset(data["local"], ("unit", "key")),
            "train_units": data["train_units"],
            "outside": subset(data["outside"], shared + ("simple", "full")),
            "declarations": {
                "external_not_used_for_selection": ds.get("external_not_used_for_selection")
            },
        }
    if k == "mix":
        return {
            name: subset(data[name], shared + ("simple", "full")) for name in ("local", "outside")
        }
    raise Conflict("未登记的动作")


def execute(k, packet, second=False):
    if k == "probe_new":
        return inquiry.inspect(packet, second)
    if k == "contrast":
        return perform(packet, second)
    if k == "prior":
        # 已人工阅读和标注的有限来源表，不声称由模型独立检索或做全文核验。
        prior = sorted(a["id"] for a in packet["sources"] if a["tag"] == "prior_prediction")
        return {
            "known": prior,
            "dynamic": sorted(a["id"] for a in packet["sources"] if a["tag"] == "prior_dynamic"),
            "records": [a["id"] for a in packet["sources"] if a["id"] not in ("M1", "S1")],
            "verified_files": 0,
        }
    if k == "review_scope":
        return {
            "n": len(packet["local"]),
            "excluded_n": len(packet["train_units"]),
            "overlap": len({r["unit"] for r in packet["local"]} & set(packet["train_units"])),
        }
    return by_action(packet, k, second)


def review_status(k):
    if k == "prior":
        return "按已标注题录交叉检查，不能代替独立全文审阅。"
    if k == "review_scope":
        return "对行键和对象归属做规则复查，其他条件依赖输入声明。"
    return "原始记录经两套算法复算一致。复算没有增加独立样本。"


def run_round(state, data, cards, actor_override=None, verify_fn=None):
    """纯本地有限动作。先取得提案和反方问题，再读这项任务被许可的资料。"""
    p = data["policy"]
    before = shortlist(state, p)
    if not before or before[0]["blocked"]:
        return None
    best = before[0]
    k = best["id"]
    a = OPS[k]
    opponent, reviewer = ACTORS[k]
    actors = [a.role, opponent, reviewer]
    if actor_override:
        actors = list(actor_override)
    if (
        len(actors) != 3
        or not all(type(x) is str and x.strip() for x in actors)
        or len({v.strip().casefold() for v in actors}) != 3
    ):
        raise Conflict("模拟执行、反方和复核职责须分开")
    s = deepcopy(state)
    body = {
        "kind": "probe",
        "task": k,
        "title": a.title,
        "focus": a.focus,
        "actors": actors,
        "round_no": None,
        "why": best["why"],
        "before": before,
        "proposal": a.before,
        "opposing": a.challenge,
        "branches": list(a.branches),
        "cost": 0,
        "scope": a.scope,
        "used": [t["ref"] for t in state["done"].values()],
        "ref": None,
        "report": None,
        "changes": {},
        "candidate_version": state["h"][a.focus]["version"],
    }
    if "received_outside" in s and k in ("external", "mix", "contrast", "probe_new"):
        data = {**data, "outside": s["received_outside"]}
    packet = dispatch_input("mix" if k in ("contrast", "probe_new") else k, data, cards)
    if k == "probe_new":
        packet["inquiry"] = deepcopy(state["inquiry"])
        body["inquiry"] = deepcopy(state["inquiry"])
        body["opposing"] = state["inquiry"]["request"]["question"]
    if k == "contrast":
        contest = competition(state, data.get("bids"))
        if not contest or not contest[0]["gain"]:
            raise Conflict("反方提案不能区分现有解释，需重新设计")
        body["contest"] = contest
        packet.update(
            winner=contest[0], a=state["done"]["slices"]["report"], tolerance=p["tolerance"]
        )
        for group in ("local", "outside"):
            packet[group] = [r for r in packet[group] if r["origin"] in contest[0]["groups"]]
        body["title"] = contest[0]["title"]
        body["why"] = f"最坏情况下排除 {contest[0]['gain']} 种预设模式。只能执行一次获准的诊断。"
    body["input"] = digest(packet)
    issues = audit_input(packet, k) if k in ("review_scope", "external", "control") else []
    if issues:
        why = "、".join(issues[:3]) + ("等" if len(issues) > 3 else "")
        s["blocked"][k] = {"why": why, "issues": issues}
        body.update(
            outcome="input_wait",
            fact=why,
            change="停止这项检查，不计作有效轮次，其他符合条件的任务照常判断。",
            review="材料条件未通过，没有可复算的结论。",
            caveat="补充或修正材料时建立新版本，不能静默改写旧记录。",
        )
    else:
        produced = execute(k, deepcopy(packet))
        recalc = (verify_fn or execute)(k, deepcopy(packet), True)
        s["spent"] += a.cost
        body.update(cost=a.cost)
        if not equivalent(produced, recalc):
            s["review_freeze"] = True
            body.update(
                outcome="review_conflict",
                fact="两条复算路径给出不同结果。",
                change="冻结该委托的自动判断。保留两份输出等待复审。",
                review="未通过",
                caveat="不写入已验收证据。",
                disputed=[produced, recalc],
            )
        else:
            ref = "E" + str(s["count"] + 1).zfill(2)
            s["count"] += 1
            s["done"][k] = {"ref": ref, "report": produced, "input": body["input"]}
            fact, change, limit = result(s, k, produced, ref, p)
            body.update(
                ref=ref,
                report=produced,
                round_no=s["count"],
                outcome="accepted",
                fact=fact,
                change=change,
                caveat=limit,
                review=review_status(k),
            )
            body["changes"] = {
                key: {"old": state["h"].get(key), "new": val}
                for key, val in s["h"].items()
                if state["h"].get(key) != val
            }
            if not body["changes"]:
                raise Conflict("缺少可以登记的进展")
    body.update(after=shortlist(s, p), brief=brief(s, p), hypotheses=s["h"])
    return body, s


def supply(state, data, rows):
    """仅对从未到达的外批补充一份合成输入；不能替换见过的外部结果。"""
    p = data["policy"]
    s = deepcopy(state)
    if (
        s["stopped"]
        or s["review_freeze"]
        or "transfer" not in p["allowed"]
        or "transfer" in s["paused"]
    ):
        raise Conflict("没有接收外批的许可")
    if (
        data["outside"] is not None
        or "received_outside" in s
        or "external" not in s["blocked"]
        or "external" in s["done"]
    ):
        raise Conflict("只可补交标记为缺失且从未使用的外批")
    packet = dispatch_input("external", {**data, "outside": rows}, [])
    problems = audit_input(packet, "external")
    if problems:
        raise Conflict("、".join(problems[:3]))
    del s["blocked"]["external"]
    s["received_outside"] = deepcopy(packet["outside"])
    return {
        "kind": "supply",
        "ref_input": digest(packet["outside"]),
        "size": len(packet["outside"]),
        "brief": brief(s, p),
        "after": shortlist(s, p),
    }, s


def add_question(state, data, proposal):
    p = data["policy"]
    new, plan = inquiry.register(state, p, proposal)
    return {
        "kind": "question",
        "inquiry": plan,
        "hypotheses": new["h"],
        "fact": "反方提供了与总体结果相容的其他情形。先登记问题，再按权限核查。",
        "changes": {"Q1": {"old": None, "new": new["h"]["Q1"]}},
        "brief": brief(new, p),
        "after": shortlist(new, p),
    }, new


def pi_action(state, data, choice, reason):
    p = data["policy"]
    s = deepcopy(state)
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 800:
        raise Conflict("负责人需记录范围和理由")
    if state["stopped"]:
        raise Conflict("已停止。重新委托须建立新版本")
    if choice == "stop":
        s["stopped"] = True
    elif choice in ("pause-transfer", "resume-transfer"):
        if "transfer" not in p["allowed"]:
            raise Conflict("不能扩大原授权")
        if choice == "pause-transfer":
            if "transfer" in s["paused"]:
                raise Conflict("已暂停")
            s["paused"].append("transfer")
        else:
            if "transfer" not in s["paused"]:
                raise Conflict("未暂停")
            s["paused"].remove("transfer")
    else:
        raise Conflict("未开放这类决定")
    s["pi"].append({"choice": choice, "reason": reason})
    return {
        "kind": "pi",
        "choice": choice,
        "reason": reason,
        "brief": brief(s, p),
        "after": shortlist(s, p),
    }, s


class Study:
    """SQLite 单委托示例。写入采用期望序号和请求号，真实执行不可在事务内调用网络。"""

    def __init__(self, spec=None, path=":memory:", cards=None):
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.executescript((ROOT / "schema.sql").read_text("utf-8-sig"))
            self.db.execute("BEGIN IMMEDIATE")
            existing = self.db.execute("SELECT * FROM study WHERE id=1").fetchone()
            if existing:
                self.spec = json.loads(existing["spec"])
                self.cards = json.loads(existing["source_cards"])
                if (spec is not None and digest(spec) != digest(self.spec)) or (
                    cards is not None and digest(cards) != digest(self.cards)
                ):
                    raise Conflict("输入已改变，请用新库建立独立版本")
                if digest([self.spec, self.cards]) != existing["binding"]:
                    raise Conflict("配置摘要不符")
            else:
                if not isinstance(spec, dict) or spec.get("demo_only") is not True:
                    raise Conflict("首次运行需要演示输入")
                self.spec = deepcopy(spec)
                self.cards = deepcopy(cards if cards is not None else sources())
                self.validate()
                s = initial(self.spec["policy"])
                binding = digest([self.spec, self.cards])
                self.db.execute(
                    "INSERT INTO study VALUES(1,?,?,?,?,?)",
                    (binding, wire(self.spec), wire(self.cards), 0, wire(s)),
                )
                self._append(
                    0, "initial", {"kind": "initial", "brief": brief(s, self.spec["policy"])}, s
                )
            self.validate()
            self.verify()
            self.db.commit()
        except Exception:
            self.db.rollback()
            self.db.close()
            raise

    def validate(self):
        validate_policy(self.spec["policy"])
        if self.spec.get("demo_only") is not True:
            raise Conflict("仅支持合成数据")
        if not all(
            k in self.spec for k in ("question", "train_units", "local", "outside", "declarations")
        ):
            raise Conflict("输入包字段不完整")
        if not isinstance(self.spec["declarations"], dict):
            raise Conflict("需要声明清单")
        if not self.cards or len({a["id"] for a in self.cards}) != len(self.cards):
            raise Conflict("资料标识重复或缺失")

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def read(self):
        row = self.db.execute("SELECT step,snapshot,binding FROM study WHERE id=1").fetchone()
        if digest([self.spec, self.cards]) != row["binding"]:
            raise Conflict("运行中配置发生变化")
        return row["step"], json.loads(row["snapshot"])

    def _append(self, seq, key, body, state):
        n = seq + 1
        prev = (
            self.db.execute("SELECT digest FROM events WHERE seq=?", (seq,)).fetchone()[0]
            if seq
            else digest([self.spec, self.cards])
        )
        seal = digest([prev, n, key, body, state])
        if not self.db.execute(
            "UPDATE study SET step=?,snapshot=? WHERE id=1 AND step=?", (n, wire(state), seq)
        ).rowcount:
            raise Conflict("上轮状态已变化")
        self.db.execute(
            "INSERT INTO events VALUES (?,?,?,?,?,?,?)",
            (n, key, body["kind"], prev, wire(body), wire(state), seal),
        )
        if body["kind"] == "probe":
            self.db.execute(
                "INSERT INTO opinions VALUES(?,?,?,?,?)",
                (n, body["opposing"], body["change"], body["review"], body["outcome"]),
            )
            if body["ref"]:
                self.db.execute(
                    "INSERT INTO evidence VALUES (?,?,?,?,?)",
                    (body["ref"], n, body["task"], body["scope"], wire(body["report"])),
                )
        elif body["kind"] == "pi":
            self.db.execute(
                "INSERT INTO pi_actions VALUES(?,?,?,?)", (key, n, body["choice"], body["reason"])
            )
        keys = state["h"].keys() if seq == 0 else body.get("changes", {}).keys()
        for k in keys:
            h = state["h"][k]
            v = h["version"]
            self.db.execute("INSERT INTO versions VALUES (?,?,?,?)", (k, v, n, wire(h)))
            for ref in h["basis"]:
                self.db.execute("INSERT INTO edges VALUES(?,?,?)", (k, v, ref))
        return body

    def step(
        self,
        expected=None,
        request=None,
        choice=None,
        note="",
        supply_rows=None,
        new_question=None,
        **test_overrides,
    ):
        n, s = self.read()
        if expected is None:
            expected = n
        if type(expected) is not int or expected < 1:
            raise Conflict("无效的期望序号")
        op = request or (("decision:" if choice else "step:") + str(expected))
        if type(op) is not str or not op.strip() or len(op) > 120 or op == "initial":
            raise Conflict("请求编号无效")
        if sum(x is not None for x in (choice, supply_rows, new_question)) > 1:
            raise Conflict("提交材料、反方提案和导师决定分开记")
        content = digest([expected, choice, note, supply_rows, new_question])

        def prior():
            r = self.db.execute("SELECT body FROM events WHERE operation=?", (op,)).fetchone()
            if not r:
                return None
            body = json.loads(r[0])
            if body.get("command") != content:
                raise Conflict("请求号已对应另一操作")
            return body

        old = prior()
        if old:
            return old
        if expected != n:
            raise Conflict("版本过期")
        if new_question is not None:
            out = add_question(s, self.spec, new_question)
        elif supply_rows is not None:
            out = supply(s, self.spec, supply_rows)
        elif choice:
            out = pi_action(s, self.spec, choice, note)
        else:
            out = run_round(s, self.spec, self.cards, **test_overrides)
        if not out:
            return None
        body, new = out
        body["command"] = content
        self.db.execute("BEGIN IMMEDIATE")
        try:
            older = prior()
            if older:
                self.db.commit()
                return older
            if self.read() != (n, s):
                raise Conflict("计划已变化，请重新读取")
            self._append(n, op, body, new)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return body

    def with_critic(self):
        """强化模式。用角色只读视图自动寻找总量解释的反例，已有同类提案就续跑。"""
        self.run()
        n, s = self.read()
        if (
            "inquiry" in s
            or s["stopped"]
            or s["review_freeze"]
            or s["done"].get("mix", {}).get("report", {}).get("residual") != 0
        ):
            return self.report()
        try:
            packet = inquiry.context(s, self.spec["policy"])
        except ValueError:
            return self.report()
        self.step(n, "critic-" + str(n), new_question=inquiry.critic(packet))
        return self.run()

    def run(self, steps=None):
        if steps is not None and (type(steps) is not int or steps < 0):
            raise ValueError("无效步数")
        for _ in range(len(OPS) + 1 if steps is None else steps):
            if self.step() is None:
                break
        return self.report()

    def verify(self):
        seq, s = self.read()
        prev = digest([self.spec, self.cards])
        cur = 0
        versions = []
        edges = []
        receipts = []
        reviews = []
        pi = []
        for row in self.db.execute("SELECT * FROM events ORDER BY seq"):
            cur += 1
            b = json.loads(row["body"])
            last = json.loads(row["after_state"])
            if cur != row["seq"] or prev != row["previous"] or b.get("kind") != row["kind"]:
                raise Conflict("事件链中断")
            prev = digest([prev, cur, row["operation"], b, last])
            if prev != row["digest"]:
                raise Conflict("事件内容不符")
            for k in last["h"] if cur == 1 else b.get("changes", {}):
                h = last["h"][k]
                versions.append((k, h["version"], cur, wire(h)))
                edges.extend((k, h["version"], ref) for ref in h["basis"])
            if row["kind"] == "probe":
                reviews.append((cur, b["opposing"], b["change"], b["review"], b["outcome"]))
                if b["ref"]:
                    receipts.append((b["ref"], cur, b["task"], b["scope"], wire(b["report"])))
            if row["kind"] == "pi":
                pi.append((row["operation"], cur, b["choice"], b["reason"]))
        if cur != seq or not cur or last != s:
            raise Conflict("事件与当前状态不一致")
        for name, want in (
            ("versions", versions),
            ("edges", edges),
            ("evidence", receipts),
            ("opinions", reviews),
            ("pi_actions", pi),
        ):
            if sorted(want) != sorted(tuple(r) for r in self.db.execute("SELECT * FROM " + name)):
                raise Conflict(name + " 投影视图与记录不符")
        return prev

    def report(self):
        self.db.execute("BEGIN")
        try:
            seq, s = self.read()
            p = self.spec["policy"]
            seal = self.verify()
            logs = [
                dict(seq=r[0], **json.loads(r[1]))
                for r in self.db.execute("SELECT seq,body FROM events WHERE seq>1 ORDER BY seq")
            ]
            return {
                "question": self.spec["question"],
                "seq": seq,
                "initial": initial(p),
                "plan": shortlist(initial(p), p),
                "events": logs,
                "state": s,
                "brief": brief(s, p),
                "available": shortlist(s, p),
                "policy": p,
                "digest": seal,
            }
        finally:
            self.db.rollback()
