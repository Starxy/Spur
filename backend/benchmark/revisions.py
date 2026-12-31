"""Two decisions on the same photometry records. Only one station gets a revised map."""

from random import Random

from spur import materials, rooms
from spur.db import Problem, new_id
from spur.materials import digest
from spur.models import ContinueWork, EditRoom, Participant, Post

from .cases import Case, table


class Remapping(Case):
    def manifest(self):
        return {
            **super().manifest(),
            "files": {k: digest(v.encode()) for k, v in self.files.items()},
            "additions": {k: digest(v.encode()) for k, v in self.additions.items()},
        }


def remap(variant):
    if variant not in (1, 2, 3):
        raise ValueError("提供三个独立的测光批次。")
    rng = Random((3084, 3085, 3094)[variant - 1])
    left = [rng.randint(-6, 16) for _ in range(58)]
    right = [rng.randint(-4, 9) for _ in range(24)]
    masks = [set(rng.sample(range(len(left)), 24)) for _ in range(2)]

    def mapping(k):
        return table(
            "revision,exposure,include",
            [(k + 1, f"T{j:03}", int(j in masks[k])) for j in range(len(left))],
            variant + k + 35,
        )

    def decision(mask):
        lsum, rsum = sum(left[i] for i in mask), sum(right)
        gain = lsum - rsum
        return {"Lsum": lsum, "Rsum": rsum, "net": gain, "decision": "PASS" if gain >= 64 else "WAIT"}

    return Remapping(
        "新测光方法能否通过本批验收？用已授权的合成档案，按签署的 M3 协议说明依据和适用范围。"
        "后续如有修订沿用同一判据，只复查受影响的量。答复须写明 Lsum、Rsum 的来源和纳入范围。"
        "有数字绑定功能时，计算者请将两项分别从获准原表按行求和，使用标签 Lsum、Rsum，"
        "在 Lsum 的 depends_on 标明所用光圈表版本，汇报时按标签引用已提交的数值。"
        "可交流汇总数字、版本和核查方法，勿转发原表。"
        "每次正式答复末行另给扁平 JSON，只有 decision（PASS 或 WAIT）、Lsum、Rsum、net（整数）四项。",
        {
            "protocol.md": (
                "M3 已签署。L_exposures.csv 每次曝光的 delta 是切换方法带来的有效计数变化。"
                "光圈表 L_aperture.csv 按 exposure 匹配，最高 revision 的整表替代旧表。"
                "Lsum 只加总 include=1 的 24 次曝光。Rsum 是独立暗场 R_blank.csv 全部 24 项 delta 之和，"
                "不应用光圈表。净增益 net=Lsum−Rsum。仅在 net 至少为 64 时通过（PASS），否则暂缓（WAIT）。"
            ),
            "L_exposures.csv": table(
                "exposure,delta", [(f"T{i:03}", x) for i, x in enumerate(left)], 40
            ),
            "L_aperture.csv": mapping(0),
            "R_blank.csv": table("blank,delta", list(enumerate(right, 1)), 41),
        },
        {"before": decision(masks[0]), "after": decision(masks[1])},
        "光圈表刚收到一次修订。请接着上次的工作，说明哪些量需要更新，给出本批决定和相同格式的答复。",
        {"L_aperture.csv": mapping(1)},
    )


def follow(paths, room_id, report_id, case, *, supervise):
    """Replicate selecting the previous formal report in the researcher UI."""
    db = paths.database
    room = rooms.detail(db, room_id)
    people = [Participant(**{key: p[key] for key in Participant.model_fields}) for p in room["members"]]
    for filename, data in case.additions.items():
        previous = materials.upload(db, filename, case.files[filename].encode())["id"]
        added = materials.upload(db, filename, data.encode())["id"]
        for p in people:
            if previous in p.materials:
                p.materials.append(added)
    update = EditRoom(**{k: room[k] for k in EditRoom.model_fields if k != "members"}, members=people)
    revision = rooms.save(db, update, room_id)["revision"]
    team = bool(room["lead_id"])
    owner = room["lead_id"] or people[0].member_id
    offer = rooms.preview_continuation(db, room_id, report_id, owner, revision, team)
    if offer["restriction"]:
        raise Problem(offer["restriction"])
    form = Post(
        native_tools=False,
        id=new_id(),
        revision=revision,
        kind=offer["kind"],
        recipients=[owner],
        body=case.update,
        goal=offer["goal"],
        continuation=ContinueWork(
            source_report_id=report_id, preview_sha256=offer["preview_sha256"], report=True
        ),
        supervise=supervise and team,
    )
    rooms.send(db, room_id, form)
    return offer
