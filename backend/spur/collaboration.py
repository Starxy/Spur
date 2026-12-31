"""The same durable queue carries human requests, handoffs and replies.

No text matching or model loop. The runtime chooses an action. This module
validates its authority and commits the resulting work with the original post.
"""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import (
    agenda,
    autonomy,
    decisions,
    deliverables,
    desktop_folders,
    discussions,
    drafts,
    evidence,
    goals,
    group_chat,
    handoffs,
    resources,
    rooms,
    science,
    supervision,
)
from .db import Problem, encode, event, new_id, one, rows, transaction
from .materials import digest, ticket_identity
from .models import valid_expected_files
from .workspace import directory

FIELDS = {
    "member_id": "复制本次 list_members 中接收人的 address（保留 @）或完整 id。不要用姓名。",
    "body": "完整问题或结论，注明可分享的证据、出处和限制。不要转发私密内容或整份材料。",
    "request_id": "自行生成的操作编号。新操作用新值，仅重试相同内容时复用。",
    "task_id": "本人收到的原委派 id，不是当轮消息编号。",
    "message_id": "本人收到的原问题 id。",
    "reason": "为什么需要复核，什么证据会改变方案。只留给研究者，给其他成员的完整问题写在 body。",
}

TOOLS = {
    "list_members": ("查看课题中可以联系的其他成员、各自的职责和当前状态。", ()),
    "list_tasks": ("查询本次委托与自己直接相关的待处理工作和剩余额度。", ()),
    "discuss_plan": (
        "收到调查结果后，请其他成员质疑候选方案。body 写可共享的提案、关键分歧与要核查的反例，不转发原件。按 study.max_reviewers 选人。",
        ("member_ids", "body", "reason", "request_id"),
    ),
    "convene": (
        "围绕同一研究问题同时咨询 2 至 4 位成员，每人预留一问一答。连续待发的同题答复可一起送达。不能代替分配任务或独立复核。",
        ("member_ids", "body", "request_id"),
    ),
    "assign_task": ("负责人分配任务。登记后等待成员提交结果。", ("member_id", "body", "request_id")),
    "remind_task": (
        "仅对本人发出的 can_remind 请求催交一次，沿用原任务和会话。计作一次跟进和一次发送。",
        ("task_id", "body", "request_id"),
    ),
    "close_task": (
        "停止等待对方答复。仅限本人发出且在 list_tasks 中标为 can_close 的请求。写明原因，之后可用新的操作编号改派或说明限制。",
        ("task_id", "body", "request_id"),
    ),
    "request_review": (
        "负责人将收到的文件交给另一位有 read_artifact 权限的成员复核。只分享选中的版本。"
        "Office 和 PDF 只复核提取出的文字。",
        ("member_id", "body", "request_id", "artifact_ids"),
    ),
    "send_message": (
        "向其他成员提出需要答复的问题，不能用咨询来分配任务。",
        ("member_id", "body", "request_id"),
    ),
    "reply_message": ("正式答复本人收到的问题，自动送回提问人。", ("message_id", "body", "request_id")),
    "submit_result": ("提交任务结果，自动发给委托人。", ("task_id", "body", "request_id")),
    "submit_report": (
        "证据齐备或已能说明限制时，正式向研究者汇报，结束本次委托。",
        ("body", "request_id"),
    ),
    "request_decision": (
        "需要研究者决定时请示。涉及取舍时用 options 说明各方案的影响，等待答复。",
        ("body", "request_id"),
    ),
}
TITLES = {
    "list_members": "查询课题名册",
    "list_tasks": "核对待处理工作",
    "convene": "发起专题会商",
    "discuss_plan": "发起方案复核",
    "assign_task": "分配任务",
    "remind_task": "发送催交提醒",
    "close_task": "结束等待",
    "request_review": "请其他成员复核文件",
    "send_message": "咨询其他成员",
    "reply_message": "答复问题",
    "submit_result": "提交结果",
    "submit_report": "提交报告",
    "request_decision": "请研究者决定",
}


def describe(tool, *, claim_review=False):
    description, keys = TOOLS[tool]
    schema = {
        "name": tool,
        "description": description,
        "annotations": {"readOnlyHint": not keys, "destructiveHint": False, "openWorldHint": False},
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": list(keys),
            "properties": {
                key: {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 8000 if key == "body" else 900 if key == "reason" else 128,
                    "description": FIELDS[key],
                }
                for key in keys
                if key not in ("artifact_ids", "member_ids")
            },
        },
    }
    props = schema["inputSchema"]["properties"]
    if tool == "request_decision":
        props["options"] = decisions.field()
    files = {"type": "array", "maxItems": 12, "items": {"type": "string"}}
    if tool in ("convene", "discuss_plan"):
        props["member_ids"] = {
            "type": "array",
            "minItems": 2 if tool == "convene" else 1,
            "maxItems": 4,
            "items": {"type": "string"},
            "description": "从 list_members 复制不同成员的 address 或完整 id，重试时保持顺序。",
        }
    if tool == "request_review":
        props["artifact_ids"] = {
            **files,
            "minItems": 1,
            "description": "从收到的 files 列表中选取待复核文件，填写各文件的完整 id。",
        }
    if tool == "remind_task":
        props["task_id"]["description"] = "本人发出、can_remind 为真的请求 id。"
    if tool == "close_task":
        props["task_id"]["description"] = "本人发出、已停止执行并且 can_close 为真的请求 id。"
    if tool == "assign_task":
        props["additional_to"] = {
            "type": "string",
            "maxLength": 128,
            "description": (
                "仅向 pending 中 active_assignee 仍在工作的成员追加不同任务时，"
                "填该成员原任务的 id。同一问题请等待结果自动送达，勿改写重派。其他情况省略。"
            ),
        }
        props["expected_files"] = {
            **files,
            "description": "可选。约定要提交的文件名，须相对于 outputs。无文件要求时省略。",
        }
    if tool in ("submit_result", "submit_report", "reply_message"):
        props.update(evidence.fields())
        props.update(drafts.fields())
        props.update(science.fields())
    if tool == "reply_message":
        props["stance"] = {
            "type": "string",
            "enum": list(autonomy.STANCES),
            "description": "仅方案复核必填。support 支持，revise 建议修改，uncertain 证据不足。在正文说明理由。",
        }
    if tool in ("submit_result", "submit_report"):
        props["files"] = {
            **files,
            "description": '可选。本人要提交的输出文件名列表，相对于 outputs，例如 ["run.py","result.csv"]。只写实际存在的文件。',
        }
    if tool == "submit_report":
        props["review_actions"] = {
            "type": "array",
            "maxItems": 8,
            "items": autonomy.Response.model_json_schema(),
            "description": "有方案复核时，逐项回应 study.opinions。填写 reply_id、action（change 修改、keep 保留、open 未决）与具体 reason。",
        }
        props["citations"] = {
            "type": "array",
            "maxItems": 12,
            "items": evidence.Citation.model_json_schema(),
            "description": "多份结果包含同名数值时，从 reported_values 选用 label、via 并说明 reason。",
        }
        props["resolutions"] = {
            "type": "array",
            "maxItems": 12,
            "items": evidence.Resolution.model_json_schema(),
            "description": "仅用 list_tasks.reviews 中的原异议与随后新送审、已通过的同版本复核，并说明解决依据。",
        }
    if tool == "submit_result" and claim_review:
        schema["inputSchema"]["required"].append("assessment")
        props["assessment"] = {
            "type": "string",
            "enum": list(science.ASSESSMENTS),
            "description": "仅独立科学复核填写。支持、部分支持、反驳或证据不足。理由和出处写在正文。",
        }
    elif tool == "submit_result":
        props["verdict"] = {
            "type": "string",
            "enum": list(handoffs.VERDICTS),
            "description": "仅文件复核必填。完整读取后选 verified（通过）或 changes（需修改），有未核实处选 uncertain。",
        }
    return schema


@dataclass
class Actor:
    group: dict
    people: dict
    post: dict
    root: dict
    member_id: str
    turn: str
    isolated: bool
    supervised: bool
    autonomous: bool
    claim_review: bool = False

    @property
    def tools(self):
        if self.claim_review:
            return ["list_tasks", "submit_result"]
        if self.root["kind"] == "message":
            return []
        names = ["list_tasks", "request_decision"]
        if self.isolated:
            return [*names, "submit_result"]
        if self.root["kind"] == "brief":
            names.extend(["list_members", "reply_message"])
            if self.supervised and (
                self.member_id == self.group["lead_id"] or self.people[self.member_id]["can_ask"]
            ):
                names.append("remind_task")
                if self.member_id != self.group["lead_id"]:
                    names.append("close_task")
            if self.people[self.member_id]["can_ask"]:
                names.append("send_message")
            if self.member_id == self.group["lead_id"]:
                if self.autonomous and "send_message" in names:
                    names.append("discuss_plan")
                return [*names, "assign_task", "close_task", "submit_report"]
        return [*names, "submit_result"]


def actor(db, turn_id):
    delivery = db.execute(
        """SELECT d.member_id,p.*,c.scope,c.chat_id,e.native_tools FROM room_deliveries d
        JOIN turn_engines e ON e.turn_id=d.turn_id
        JOIN turns t ON t.id=d.turn_id JOIN room_channels c ON c.chat_id=t.chat_id
        JOIN room_posts p ON p.id=d.post_id WHERE d.turn_id=?""",
        (turn_id,),
    ).fetchone()
    if not delivery:
        return None
    rooms.check_delivery(db, turn_id)
    group = rooms.room(db, delivery["room_id"])
    people = {p["member_id"]: p for p in rooms.roster(db, group["id"]) if not p["disabled"]}
    if (
        delivery["member_id"] not in people
        or delivery["sender_id"]
        and delivery["sender_id"] not in people
    ):
        raise Problem("当前成员不在有效名册中。")
    root = rooms.post_record(db, group, delivery["root_id"])
    isolated = bool(delivery["scope"] and delivery["scope"] != root["id"])
    if delivery["native_tools"] and not isolated:
        for person in people.values():
            person["native_tools"] = True
    return Actor(
        group,
        people,
        dict(delivery),
        root,
        delivery["member_id"],
        turn_id,
        isolated,
        bool(supervision.setting(db, root["id"])),
        autonomy.enabled(db, root["id"]),
        bool(science.review_selection(db, root["id"])),
    )


def return_status(db, who):
    # Include only requests from this channel and only the delivery state,
    # never the answer, attachment metadata or verdict of an unseen return.
    return rows(
        db,
        """
        SELECT p.id AS task_id,d.member_id AS recipient,
               CASE WHEN t.id=me.id OR (t.sent_at IS NOT NULL AND t.seq<=me.seq AND t.status='done')
                    THEN 'delivered' WHEN t.status='queued' THEN 'returning' ELSE 'check_receipt' END AS status
        FROM room_posts p JOIN turns src ON src.id=p.source_turn
        JOIN room_deliveries d ON d.post_id=p.id
        JOIN room_posts a ON a.reply_to=p.id AND a.kind IN ('submit_result','reply_message')
        LEFT JOIN discussion_batches b ON b.reply_id=a.id
        JOIN room_deliveries r ON r.post_id=coalesce(b.first_reply_id,a.id) JOIN turns t ON t.id=r.turn_id
        JOIN turns me ON me.id=? AND me.session_id=t.session_id AND me.session_id=src.session_id
        WHERE p.root_id=? AND p.sender_id=? AND p.kind IN ('assign_task','send_message')
        ORDER BY p.seq""",
        (who.turn, who.root["id"], who.member_id),
    )


def tasks(db, who):
    root = who.root["id"]
    # A queued incoming question has its own future turn. Do not show it to a
    # concurrently running recipient before the runtime has received it.
    received = {
        r[0]
        for r in db.execute(
            """
        SELECT d.post_id FROM room_deliveries d JOIN room_posts p ON p.id=d.post_id
        JOIN turns t ON t.id=d.turn_id WHERE p.root_id=? AND d.member_id=?
        AND (t.sent_at IS NOT NULL OR t.id=?) AND t.session_id=(SELECT session_id FROM turns WHERE id=?)""",
            (root, who.member_id, who.turn, who.turn),
        )
    }
    waiting = rooms.pending(db, root)
    visible = [
        {k: v for k, v in p.items() if k not in ("origin_chat", "target_chat")}
        for p in waiting
        if p["origin_chat"] == who.post["chat_id"] or p["id"] in received
    ]
    closable = rooms.stalled(db, root) if "close_task" in who.tools else {}
    active = supervision.active_assignments(db, who, waiting)
    for p in visible:
        if p["id"] in active:
            p["active_assignee"] = who.people[active[p["id"]]]["name"]
        if p["id"] in closable and p["sender_id"] == who.member_id:
            p["can_close"] = True
            if "remind_task" in who.tools and supervision.can_remind(db, root, p["id"], waiting):
                p["can_remind"] = True
        if p["kind"] == "assign_task":
            p["expected_files"] = deliverables.requirements(db, p["id"])["expected_files"]
    result = {
        "pending": visible,
        "failures": [] if who.isolated else rooms.failures(db, root, who.member_id),
        "remaining": rooms.MAX_DELIVERIES - rooms.usage(db, root),
        "available_for_new_work": rooms.available(db, root, waiting),
    }
    if not who.isolated and (receipts := return_status(db, who)):
        result["handoffs"] = receipts
    if not who.isolated and (topics := discussions.inbox(db, who)):
        result["discussions"] = topics
    if who.autonomous and not who.isolated:
        result["study"] = autonomy.status(db, who, result)
    if "submit_report" in who.tools:
        opinions = evidence.reviews(db, who)
        if opinions:
            result["reviews"] = [
                {k: r[k] for k in ("id", "task_id", "verdict", "fully_read")} for r in opinions
            ]
        published = evidence.incoming(db, who)
        if published:
            result["reported_values"] = [
                {k: f[k] for k in ("label", "value", "unit", "via")} for f in published
            ]
    if who.root["kind"] == "brief" and who.member_id == who.group["lead_id"]:
        if who.supervised:
            result["follow_up_budget"] = supervision.budget(db, root)
        result["delivery_check"] = deliverables.check(db, root, root, who.turn)
        result["isolated_review"] = deliverables.isolated(db, root)
    elif who.isolated:
        result["isolated_review"] = True
    elif who.post["kind"] == "assign_task":
        result["delivery_check"] = deliverables.check(db, root, who.post["id"], who.turn)
    return result


def context(db, turn_id):
    who = actor(db, turn_id)
    if not who:
        return None
    group, post = who.group, who.post
    sender = who.people.get(post["sender_id"])
    person = who.people[who.member_id]
    if who.claim_review:
        return {
            "tools": who.tools,
            "data": {
                "kind": post["kind"],
                "id": post["id"],
                "from": "研究者",
                "claim_review": True,
                "task_id": who.root["id"],
                **goals.context(db, who),
            },
        }
    # A project description may change while a commission or message is queued.
    # Use the original wording; actor() above still verifies live access.
    original = json.loads(
        one(
            db,
            "SELECT settings_json FROM room_versions WHERE room_id=? AND revision=?",
            (group["id"], who.root["revision"]),
        )["settings_json"]
    )
    data = {
        "title": original["title"],
        "goal": original["goal"],
        "my_duty": person["duty"] or person["role"],
        "kind": post["kind"],
        "from": sender["name"] if sender else "研究者",
        "id": post["id"],
    }
    if post["topic_id"]:
        topic = agenda.topic(db, group["id"], post["topic_id"])
        data.update(project_task=post["task_title"], topic=topic["title"])
    elif who.root["task_title"] and goals.is_owner(who):
        data["project_task"] = who.root["task_title"]
    data.update(handoffs.attach_context(db, post))
    if (
        post["kind"] == "send_message"
        and db.execute(
            "SELECT 1 FROM discussion_questions WHERE question_id=?", (post["id"],)
        ).fetchone()
    ):
        data["discussion"] = "专题会商，只需用 reply_message 回答发起人。不要向其他人转发。"
    if post["kind"] == "reply_message" and (others := discussions.also_received(db, post["id"])):
        for other in others:
            if summary := evidence.public_summary(db, other["id"]):
                other["evidence"] = summary
        data["also_received"] = others
    if post["kind"] in ("submit_result", "reply_message"):
        published = evidence.public_summary(db, post["id"])
        if published:
            data["evidence"] = published
    if post["quote_turn"]:
        cited = one(
            db,
            """SELECT t.answer,json_extract(s.member_json,'$.name') AS author
            FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.id=?""",
            (post["quote_turn"],),
        )
        data.update(quote=cited["answer"], quote_author=cited["author"])
    if post["quote_post"]:
        cited = rooms.post_record(db, group, post["quote_post"])
        author = who.people.get(cited["sender_id"])
        data.update(quote=cited["body"], quote_author=author["name"] if author else "研究者")
    if post["reply_to"]:
        ref = rooms.post_record(db, group, post["reply_to"])
        data["in_reply_to"] = {"id": ref["id"], "kind": ref["kind"], "body": ref["body"]}
        if post["kind"] == "decision" and (options := decisions.options(db, ref["id"])):
            data["in_reply_to"]["options"] = options
            data["researcher_choice"] = decisions.selection(db, post["id"])
    if post["kind"] == "message":
        packet = json.loads(post["context_json"])
        if isinstance(packet, dict) and packet.get("panel_lead"):
            chair = packet["panel_lead"] == who.member_id
            data["panel_role"] = "chair" if chair else "reviewer"
            if chair:
                # The queue waits for terminal receipts. Never expose partial output from
                # a failed run, runtime diagnostics, private notes, or another discussion.
                data["opinions"] = rows(
                    db,
                    """SELECT t.id, json_extract(s.member_json,'$.name') AS author,
                       CASE WHEN t.status='done' THEN t.answer END AS body
                       FROM room_deliveries d JOIN turns t ON t.id=d.turn_id
                       JOIN sessions s ON s.id=t.session_id
                       WHERE d.post_id=? AND t.id<>? ORDER BY t.seq""",
                    (post["id"], turn_id),
                )
        else:
            data["recent_group_excerpts"] = packet
            if discussion := group_chat.context(db, who):
                data["group_discussion"] = discussion
            else:
                data["addressed"] = [
                    who.people[mid]["name"] for mid in json.loads(post["recipients_json"])
                ]
    else:
        data.update(tasks(db, who))
        data.update(goals.context(db, who))
        if reason := supervision.reason(db, post["id"]):
            if reason == "remind":
                data["kind"] = "reminder"
                # Resume the original assignment. Its already delivered file
                # versions still require a full read and a review verdict.
                data.update(handoffs.attach_context(db, ref))
                data["task_id" if ref["kind"] == "assign_task" else "message_id"] = ref["id"]
            else:
                data.update(kind="supervision", reason=reason)
                data["from"] = "Spur"
        for failure in data["failures"]:
            if failure["notice_id"] == post["id"]:
                data.update({"kind": "delivery_failure", "from": "Spur", "failure": failure})
        if post["kind"] == "assign_task":
            data["task_id"] = post["id"]
        elif post["kind"] == "send_message":
            data["message_id"] = post["id"]
    return {"tools": who.tools, "data": data}


def member_addresses(who):
    # A short address is valid only in this commission's current roster.
    # A collision leaves both recipients reachable only by their full ids.
    addresses = {mid: "@" + digest(f"{who.root['id']}:{mid}".encode())[:8] for mid in who.people}
    counts = Counter(addresses.values())
    return {mid: addr if counts[addr] == 1 else mid for mid, addr in addresses.items()}


def contacts(db, who):
    result = []
    addresses = member_addresses(who)
    for mid, p in who.people.items():
        if mid == who.member_id:
            continue
        busy = db.execute(
            """SELECT 1 FROM chats c JOIN turns t ON c.id=t.chat_id
            WHERE c.member_id=? AND t.status IN ('preparing','running','sending','queued','stopping') LIMIT 1""",
            (mid,),
        ).fetchone()
        result.append(
            {
                "id": mid,
                "address": addresses[mid],
                "name": p["name"],
                "role": p["role"],
                "duty": p["duty"],
                "runtime": p["runtime"],
                "model": p["model"],
                "can_ask": p["can_ask"],
                "busy": bool(busy),
                "environment": "native" if p.get("native_tools") else p["environment"],
                "terminal": "write" if p.get("native_tools") else p["terminal"],
                "tools": [
                    name
                    for name in desktop_folders.available(db, p["tools"])
                    if (name != "request_review" or who.group["lead_id"] == mid)
                    and (name != "convene" or p["can_ask"])
                    and (
                        not p.get("native_tools")
                        or name.startswith("srv_")
                        or resources.native_tool(name, bool(p["materials"] or p["library"]))
                    )
                ],
                "skills": [
                    one(db, "SELECT name,version FROM skills WHERE id=?", (key,)) for key in p["skills"]
                ],
                "lead": who.group["lead_id"] == mid,
            }
        )
    return {
        "members": result,
        "member_id_hint": "向其他成员发送请求时可直接复制 address 到 member_id（保留 @），仅本次委托有效。完整 id 也可用。",
    }


def validate(who, tool, args):
    if not who or not (
        tool in who.tools
        or (
            tool == "convene"
            and "send_message" in who.tools
            and tool in who.people[who.member_id]["tools"]
        )
        or (
            tool == "request_review"
            and "assign_task" in who.tools
            and "request_review" in who.people[who.member_id]["tools"]
        )
    ):
        raise Problem("本轮未授权这项协作操作。")
    optional = {
        "request_decision": {"options"},
        "assign_task": {"expected_files", "additional_to"},
        "reply_message": {"facts", "limitations", "stance"},
        "submit_result": {"files", "verdict", "facts", "limitations", "assessment"},
        "submit_report": {"files", "facts", "citations", "limitations", "resolutions", "review_actions"},
    }.get(tool, set())
    if tool in ("submit_result", "submit_report", "reply_message"):
        optional.update({"takeaway", "source_ids", "claims", "hypotheses"})
    if not isinstance(args, dict) or set(args) - optional != set(TOOLS[tool][1]):
        raise Problem(
            f"{tool} 只接受这些必填字段：{', '.join(TOOLS[tool][1]) or '无参数'}。发送人由后台核对。"
        )
    for name, value in args.items():
        if name in ("claims", "hypotheses"):
            if not isinstance(value, list) or len(value) > 6:
                raise Problem("请用数组提交假设和主张，每类最多 6 条。")
            continue
        if name == "options":
            continue  # Parsed as structured options before accepting or replaying a request.
        if name == "member_ids":
            minimum = 1 if tool == "discuss_plan" else 2
            if (
                not isinstance(value, list)
                or not minimum <= len(value) <= 4
                or not all(isinstance(v, str) and 0 < len(v) <= 128 for v in value)
            ):
                raise Problem(f"会商需要 {minimum} 至 4 位不同成员的 address 或完整 id 数组。")
            continue
        if name == "review_actions":
            if not isinstance(value, list) or len(value) > 8 or (value and not who.autonomous):
                raise Problem("仅自主研究可以逐项回应复核意见，最多 8 项。")
            continue
        if name == "source_ids":
            if (
                not isinstance(value, list)
                or len(value) > 12
                or not all(isinstance(v, str) and len(v) == 32 for v in value)
                or len(value) != len(set(value))
            ):
                raise Problem("source_ids 请填写最多 12 个不同的来源编号。")
            continue
        if name in ("facts", "citations", "resolutions"):
            if not isinstance(value, list) or len(value) > 12:
                raise Problem(f"{name} 请使用对象数组，每类最多 12 条。不需要时请省略。")
            continue
        if name == "expected_files":
            if not valid_expected_files(value):
                raise Problem("请约定 1 至 12 个不同的有效输出文件名。")
            continue
        if name == "files" and value == []:
            continue
        if name in ("files", "artifact_ids"):
            handoffs.validate_list(value)
            continue
        limit = {"body": 8000, "limitations": 1500, "takeaway": 600, "reason": 900}.get(name, 128)
        if not isinstance(value, str) or not value.strip() or "\x00" in value or len(value) > limit:
            raise Problem(f"{name} 须为非空文本，最多 {limit} 个字符。可选参数不用时请省略。")


def cycle(open_items, sender, target):
    # New requests must not make the requester wait on itself, even indirectly.
    todo = [target]
    seen = set()
    while todo:
        node = todo.pop()
        if node == sender:
            return True
        if node and node not in seen:
            seen.add(node)
            todo.extend(item["target"] for item in open_items if item["sender_id"] == node)
    return False


def route(db, who, tool, args, base=None):
    # Some runtimes emit empty optional text even when no restriction or
    # verdict applies. Treat it as absent before checking idempotency. A
    # review still needs its verdict and a pending conflict still needs a reason.
    optional_text = {
        "reply_message": ("limitations", "takeaway", "stance"),
        "submit_result": ("limitations", "verdict", "takeaway", "assessment"),
        "submit_report": ("limitations", "takeaway"),
        "assign_task": ("additional_to",),
    }.get(tool)
    if optional_text and isinstance(args, dict):
        args = {
            k: v
            for k, v in args.items()
            if not (k in optional_text and isinstance(v, str) and not v.strip())
        }
    validate(who, tool, args)
    options = decisions.validate(args["options"]) if "options" in args else []
    is_review = tool == "request_review"
    if is_review:
        tool = "assign_task"
    if tool == "list_members":
        return contacts(db, who)
    if tool == "list_tasks":
        return tasks(db, who)
    if tool in ("convene", "discuss_plan"):

        def send(message):
            return route(db, who, "send_message", message)

        if tool == "discuss_plan":
            return autonomy.discuss(db, who, args, member_addresses(who), send, tasks(db, who)["study"])
        result = discussions.convene(db, who, args, member_addresses(who), send)
        if result.get("duplicate") and autonomy.is_review(db, result["id"]):
            raise Problem("此操作编号已用于方案复核。")
        return result
    sender, root = who.member_id, who.root["id"]
    # A fresh reviewer cannot know which operation ids its other sessions used.
    request = args["request_id"]
    if who.isolated:
        request = who.post["scope"] + ":" + request
    known = db.execute(
        "SELECT * FROM room_posts WHERE root_id=? AND sender_id=? AND request_id=?",
        (root, sender, request),
    ).fetchone()
    if (
        known
        and db.execute(
            "SELECT 1 FROM discussion_questions WHERE question_id=?", (known["id"],)
        ).fetchone()
    ):
        raise Problem("此操作编号已用于专题会商。")
    if tool in ("close_task", "remind_task"):
        post = rooms.post_record(db, who.group, args["task_id"])
        if post["root_id"] != root or post["sender_id"] != sender:
            raise Problem("只能处理本人在本次委托中发出的请求。")
        if known:
            if (
                known["kind"] != "follow_up"
                or known["reply_to"] != post["id"]
                or known["body"] != args["body"]
                or (supervision.reason(db, known["id"]) == "remind") != (tool == "remind_task")
            ):
                raise Problem("此操作编号已用于不同内容。")
            return {"id": known["id"], "duplicate": True}
        goals.ensure_current(db, who.turn)
        if tool == "remind_task":
            return supervision.remind(db, who, post, request, args["body"])
        return rooms.close_stalled(db, who.group, post, actor=who, request=request, reason=args["body"])
    ref = args.get("task_id") or args.get("message_id")
    target = args.get("member_id")
    if target and target.startswith("@"):
        target = next((mid for mid, addr in member_addresses(who).items() if addr == target), target)
    if target and (target == sender or target not in who.people):
        raise Problem(
            "未发出。请从本次 list_members 复制对方的 address 到 member_id，保留 @，或使用完整 id。"
        )
    if ref:
        original = db.execute(
            """SELECT p.* FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
            JOIN turns t ON t.id=d.turn_id JOIN turns me ON me.id=?
            WHERE p.id=? AND p.root_id=? AND d.member_id=? AND t.seq<=me.seq AND t.chat_id=me.chat_id AND p.kind=?""",
            (who.turn, ref, root, sender, "assign_task" if tool == "submit_result" else "send_message"),
        ).fetchone()
        if not original:
            raise Problem("只能答复本次委托中实际交给自己的工作，请核对原始编号。")
        target = original["sender_id"]
    recipients = [target] if target else []
    if known:
        if known["kind"] == "request_decision" and decisions.options(db, known["id"]) != options:
            raise Problem("此操作编号已用于不同方案。")
        if deliverables.requirements(db, known["id"])["expected_files"] != args.get(
            "expected_files", []
        ):
            raise Problem("此操作编号已用于不同的文件提交要求。")
        files = handoffs.attached(db, known["id"])
        verdict = handoffs.verdict(db, known["id"])
        if [f["id" if is_review else "name"] for f in files] != args.get(
            "artifact_ids" if is_review else "files", []
        ) or (verdict and verdict["verdict"]) != args.get("verdict"):
            raise Problem("此操作编号已用于不同的文件或结论。")
        if not evidence.same_request(db, known, args) or (
            known["kind"],
            known["reply_to"],
            known["recipients_json"],
        ) != (
            tool,
            ref,
            encode(recipients),
        ):
            raise Problem("此操作编号已用于不同内容。")
        return {"id": known["id"], "duplicate": True, **({"files": files} if files else {})}
    if rooms.terminal(db, root):
        raise Problem("本次委托已经结束。")
    goals.ensure_current(db, who.turn)
    if ref and db.execute("SELECT 1 FROM task_failures WHERE task_id=?", (ref,)).fetchone():
        raise Problem("这项请求已中止，请等待提出请求的成员重新安排。")
    if ref and rooms.answered(db, ref):
        raise Problem("这条工作已经答复过。")
    waiting = rooms.pending(db, root)
    if tool in ("assign_task", "send_message", "request_decision"):
        if (
            tool == "assign_task"
            and not is_review
            and args.get("expected_files")
            and deliverables.requirements(db, root)["require_review"]
        ):
            issue = deliverables.review_issue(
                who.people.values(), sender, args["expected_files"], target
            )
            if issue:
                raise Problem(issue)
        if sender != who.group["lead_id"] and not any(
            p["target"] == sender for p in tasks(db, who)["pending"]
        ):
            raise Problem("你已提交本次任务的结果，不能再发起新请求。")
        if target and cycle(waiting, sender, target):
            raise Problem("这会导致互相等待，请先答复已有问题或请研究者决定。")
        if (
            target
            and not is_review
            and any(
                r["status"] == "returning"
                and r["recipient"] == target
                and db.execute(
                    "SELECT 1 FROM room_posts WHERE id=? AND kind=? AND body=?",
                    (r["task_id"], tool, args["body"]),
                ).fetchone()
                for r in return_status(db, who)
            )
        ):
            raise Problem("对方的答复正在发送。请结束本轮，等待答复送达，不要重复分配任务。")
        if any(
            p["origin_chat"] == who.post["chat_id"]
            and p["target"] == target
            and p["kind"] == tool
            and (not target or p["body"] == args["body"])
            for p in waiting
        ):
            raise Problem("已有相同的待办，不要重复发送。")
        if tool == "assign_task" and not is_review:
            active = supervision.active_assignments(db, who, waiting)
            outstanding = [key for key, mid in active.items() if mid == target]
            # This is an enqueue precondition, not a reply. Keep the original
            # return open and let an accepted operation replay after it closes.
            if "additional_to" in args and args["additional_to"] not in outstanding:
                raise Problem(
                    "原委派状态或接收人已变。请查 list_tasks，不能用过期的 additional_to 追加。"
                )
            if outstanding and "additional_to" not in args:
                raise Problem(
                    f"未发出。该成员仍在处理原委派 {outstanding[-1]}，提交结果后会自动通知你。"
                    "同一问题请结束本轮等待。仅追加不同的工作时，才在 additional_to 填原委派 id。"
                )
        if rooms.available(db, root, waiting) < len(recipients) + 1:
            raise Problem("本次委托的剩余额度只够接收答复。请说明限制并收束工作。")
    if tool in ("submit_report", "submit_result", "reply_message"):
        # An unrelated inbound consultation is independent of the recipient's own assignment.
        if (tool == "submit_report" and waiting) or any(
            p["origin_chat"] == who.post["chat_id"] for p in waiting
        ):
            raise Problem("还有待答复的工作，请核对 list_tasks，先完成答复或结束本轮等待后台通知。")
        if db.execute(
            """SELECT 1 FROM room_posts p JOIN room_deliveries d ON d.post_id=p.id
             JOIN turns t ON t.id=d.turn_id WHERE p.root_id=? AND t.chat_id=?
             AND p.kind IN ('reply_message','submit_result','decision','follow_up')
             AND t.status IN ('queued','blocked','unknown')""",
            (root, who.post["chat_id"]),
        ).fetchone():
            raise Problem("有新的答复或补充要求正在排队。请结束本轮，等收到新消息后再提交。")
    if recipients and rooms.usage(db, root) >= rooms.MAX_DELIVERIES:
        raise Problem("本次委托已达到发送次数上限，请研究者处理。")
    plan_report = None
    if tool == "reply_message":
        autonomy.check_reply(db, ref, args)
    if tool == "submit_report" and who.autonomous:
        plan_report = autonomy.report(tasks(db, who)["study"], args)
    review_result = (
        handoffs.review(db, who, ref, args.get("verdict")) if tool == "submit_result" else None
    )
    files = []
    if is_review:
        files = handoffs.forward(db, who, target, args["artifact_ids"])
    if args.get("files"):
        sid = one(db, "SELECT session_id FROM turns WHERE id=?", (who.turn,))["session_id"]
        files = handoffs.save_files(db, who, directory(base, "work", sid, "workspace"), args["files"])
    body, proof = args["body"], None
    if tool in ("submit_report", "submit_result") or (
        tool == "reply_message"
        and (
            {
                "facts",
                "limitations",
                "takeaway",
                "source_ids",
                "stance",
                "claims",
                "hypotheses",
            }.intersection(args)
            or evidence.conflicts(db, who, ref)
        )
    ):
        body, proof = evidence.prepare(db, who, ref or root, args, files)
        if research := science.prepare(db, who, args, body):
            proof["science"] = research
    saved = rooms.enqueue(
        db,
        who.group,
        key=new_id(),
        kind=tool,
        recipients=recipients,
        body=body,
        root=root,
        sender=sender,
        source=who.turn,
        request=request,
        reply_to=ref,
        expected_files=args.get("expected_files"),
        fresh_review=is_review and deliverables.isolated(db, root),
    )
    handoffs.link(db, saved["id"], files, review_result)
    if options:
        decisions.save(db, saved["id"], options)
    if tool == "reply_message" and args.get("stance"):
        db.execute("INSERT INTO plan_opinions VALUES (?,?)", (saved["id"], args["stance"]))
    if plan_report:
        db.execute(
            "INSERT INTO plan_reports VALUES (?,?,?,?)", (saved["id"], *(encode(v) for v in plan_report))
        )
    if proof:
        evidence.save(db, saved["id"], args, proof)
        if (
            tool != "reply_message"
            or args.get("stance")
            or args.get("takeaway")
            or args.get("source_ids")
            or proof["facts"]
            or proof["limitations"]
        ):
            drafts.capture(db, who, saved["id"], args, body, proof)
    check = {}
    if tool in ("submit_result", "submit_report"):
        check = {"delivery_check": deliverables.check(db, root, ref or root, who.turn)}
    return {
        "id": saved["id"],
        "state": "queued" if recipients else "submitted",
        **check,
        **({"files": handoffs.attached(db, saved["id"])} if files else {}),
    }


def invoke(path: Path, ticket, tool, args):
    with transaction(path) as db:
        identity = ticket_identity(db, ticket)
        who = actor(db, identity["id"])
        db.execute("SAVEPOINT handoff")
        try:
            if identity["status"] == "preparing":
                raise Problem("本轮尚未发送。")
            result = route(db, who, tool, args, path.parent)
        except (Problem, OSError) as error:
            db.execute("ROLLBACK TO handoff")
            if isinstance(error, evidence.Conflict):
                evidence.record(db, who.turn, error)
            exc = (
                error if isinstance(error, Problem) else Problem("无法打开待提交的文件，请检查工作区。")
            )
            event(
                db,
                identity["id"],
                "denied",
                "已拒绝协作请求" + (" · " + tool if tool in TOOLS else ""),
                str(exc),
            )
            return {"error": str(exc)}
        title = TITLES[tool] if not result.get("duplicate") else "已核对原操作，没有重复发送"
        event(db, identity["id"], "team", title, result.get("id", ""))
        return result
