"""Small disposable projects for UI tests. Not imported by the application."""

from spur import agenda, materials, memory, room_folders, service, starters, welcome
from spur.db import new_id
from spur.models import Member, Participant, Room


def create(paths, *, reading=False):
    db = paths.database
    welcome.install(paths)
    skills = {s["starter"]: s["id"] for s in service.overview(db)["skills"] if "starter" in s}
    files = {"本轮问题.md": "测试说明", "覆盖.csv": "id,n\n1,4", "文献笔记.md": "记录 PANEL 描述对照。"}
    ids = [materials.upload(db, name, body.encode())["id"] for name, body in files.items()]
    names = ["沈言", "林溪", "许澄"] if reading else ["宋明", "潘雨", "韩冬"]
    methods = [("frame", "synthesize", "critique"), ("sources", "frame"), ("hypotheses", "sources")]
    people = []
    for i, name in enumerate(names):
        role = welcome.TEAM[("沈言", "林溪", "许澄")[i]]
        tools = ["search_material", "record_finding"]
        if not i:
            tools.append("convene")
        python = reading and i == 2
        if python:
            tools += ["write_output", "run_python"]
        grants = [skills[k] for k in starters.group(methods[i])]
        person = Member(
            name=name,
            role=role["role"],
            color=role["color"],
            runtime="agy" if reading and i == 0 else "codex",
            model=("gemini-4-neon" if not i else "gpt-6.3-astra") if reading else "gpt-6.2-sol",
            tools=tools,
            skills=[skills[k] for k in starters.group((*methods[i], "frame"))] if i == 2 else grants,
            environment="python" if python else "standard",
        )
        saved = service.save_member(db, person)
        people.append(
            Participant(
                member_id=saved["id"],
                revision=saved["revision"],
                can_ask=not i,
                tools=tools,
                skills=grants,
                environment=person.environment,
                materials=ids[:2],
            )
        )
    room = Room(
        kind="project",
        title="文献选句核对" if reading else "台站信息的可比性",
        goal="核对同批记录能否比较",
        members=people,
        lead_id=people[0].member_id,
    )
    key = room_folders.create(paths, room)["id"]
    if not reading:
        for i, (title, prompt) in enumerate(
            [
                ("比较同一批记录的两种读法", "对照同批测量。"),
                ("核查已有研究的对照和反例", "请核对先例题录。"),
                ("共同样本有哪些", "列出共同人数的上下界。"),
                ("查明编号格式", "核对编号。"),
            ]
        ):
            q = agenda.Question(
                id=new_id(),
                revision=1,
                version=0,
                title=title,
                prompt=prompt,
                owner_id=people[i].member_id if i < 3 else None,
                resolution="已核对。" if i == 3 else "",
            )
            agenda.save(db, key, q)
            if i < 2:
                memory.save(
                    db,
                    memory.Note(
                        id=new_id(),
                        version=0,
                        room_id=key,
                        room_revision=1,
                        question_id=q.id if i else None,
                        body="调研线索 P3 可回读。" if i else "注意文件版本。",
                    ),
                )
    return {"room_id": key}
