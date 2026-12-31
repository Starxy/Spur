"""Browser and desktop share one inspect-before-install path for complete packages."""

import base64
import io
import stat
import zipfile
from dataclasses import replace

import pytest

from spur import resources, skill_import, starters
from spur.db import Problem, transaction

from .test_api import make_client
from .test_authorization import synthetic_pdf


def b64(data):
    return base64.b64encode(data).decode()


def archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as writer:
        for name, data in files.items():
            writer.writestr(name, data)
    return {"archive": b64(output.getvalue())}


def examples(*keys):
    return {
        f"{bundle.slug}/{name}": data
        for key in keys
        for bundle in [starters.package(key)]
        for name, data in bundle.files.items()
    }


def selection(review):
    return dict(
        slug=review["slug"], checksum=review["sha256"], previous=(review["previous"] or {}).get("id")
    )


def test_zip_many_select_some_and_exact_roundtrip(paths):
    files = examples("sources", "hypotheses", "frame")
    files["scientific-critical-thinking/agents/openai.yaml"] = (
        b"policy:\n  allow_implicit_invocation: false\n"
    )
    files["scientific-critical-thinking/references/a.pdf"] = synthetic_pdf().getvalue()
    files["README.md"] = b"Not part of a skill"
    body = archive(files)
    with make_client(paths) as client:

        def submit(**options):
            return client.post("/api/skill-import", json={**body, **options})

        first = submit().json()
        assert first["ignored"] == 1 and len(first["items"]) == 3
        assert client.get("/api/state").json()["skills"] == []
        assert not paths.skills.exists()
        chosen = next(item for item in first["items"] if item["slug"] == "scientific-critical-thinking")
        assert chosen["slug"] == "scientific-critical-thinking" and chosen["explicit_only"]
        assert any("Synthetic record Q48" in f["text"] for f in chosen["files"])
        items = [selection(chosen)]
        saved = submit(selected=items).json()["saved"]
        assert len(saved) == 1 and saved[0]["version"] == 1
        key = saved[0]["id"]
        assert submit(selected=items).json()["saved"][0]["id"] == key
        download = client.get(f"/api/skills/{key}/archive")
        assert download.status_code == 200 and download.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(download.content)) as data:
            assert {n: data.read(n) for n in data.namelist()} == {
                k: v for k, v in files.items() if k.startswith("scientific-critical-thinking/")
            }
        reopened = submit(archive=b64(download.content)).json()["items"][0]
        assert reopened["state"] == "same" and reopened["sha256"] == chosen["sha256"]
        assert not paths.skills.exists()
        assert len(client.get("/api/state").json()["skills"]) == 1


def test_codex_metadata_and_svg_survive_import_without_enabling_icons_or_tools(paths):
    files = {
        "review/SKILL.md": b"---\nname: review\ndescription: Review a draft.\n---\nUse the guide.",
        "review/agents/openai.yaml": (
            "interface:\n"
            "  display_name: 文稿核对\n"
            "  short_description: 对照改动与原文\n"
            "  icon_small: ./assets/review.svg\n"
            "  default_prompt: Use $review to check this draft.\n"
            "policy:\n  allow_implicit_invocation: false\n"
            "dependencies:\n  tools: [{type: mcp, value: review-service}]\n"
        ).encode(),
        "review/assets/review.svg": b'<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>',
    }
    body = archive(files)
    with make_client(paths) as client:
        preview = client.post("/api/skill-import", json=body).json()["items"][0]
        asset = next(f for f in preview["files"] if f["path"].endswith(".svg"))
        assert asset["text"].encode() == files["review/assets/review.svg"]
        response = client.post("/api/skill-import", json={**body, "selected": [selection(preview)]})
        response.raise_for_status()
        assert response.json()["saved"][0]["display_name"] == "文稿核对"
        state = client.get("/api/state").json()
        (item,) = state["skills"]
        assert item["name"] == item["slug"] == "review"
        assert item["display_name"] == "文稿核对"
        assert item["short_description"] == "对照改动与原文" and item["explicit_only"]
        assert "default_prompt" not in item and "icon_small" not in item
        assert all("review-service" not in str(t) for t in state["tools"])
        with zipfile.ZipFile(io.BytesIO(client.get(f"/api/skills/{item['id']}/archive").content)) as z:
            assert {name: z.read(name) for name in z.namelist()} == files


def test_desktop_directory_updates_are_atomic_and_do_not_overwrite_user_edits(paths):
    paths = replace(paths, desktop=True)
    files = examples("sources", "frame")

    def submit(selected=None):
        form = skill_import.Request(
            files=[{"path": "some-folder/" + p, "data": b64(raw)} for p, raw in files.items()],
            selected=selected,
        )
        return skill_import.submit(paths, form)

    items = submit()["items"]
    assert len(items) == 2
    first, second = sorted(map(selection, items), key=lambda s: s["slug"], reverse=True)
    good = submit([first])["saved"][0]
    assert good["working"] == "created"
    local = paths.skills / first["slug"] / "SKILL.md"
    local.write_text("edited", encoding="utf-8")
    files["scientific-critical-thinking/references/evidence_hierarchy.md"] = b"change"
    with pytest.raises(Problem, match="有变化"):
        submit([second, first])
    with transaction(paths.database, write=False) as db:
        assert len(resources.catalog(db)["skills"]) == 1
    assert not (paths.skills / second["slug"]).exists()
    item = next(item for item in submit()["items"] if item["slug"] == first["slug"])
    assert [f["path"] for f in item["files"] if f["state"] == "changed"] == [
        "references/evidence_hierarchy.md"
    ]
    result = submit([selection(item)])["saved"][0]
    assert result["version"] == 2 and result["working"] == "kept" and local.read_text() == "edited"


@pytest.mark.parametrize(
    "bad",
    [
        "../b.md",
        "/a.md",
        r"C:\a.md",
        "references/../file.txt",
        "scripts/aux.py",
        "assets/file.exe",
        "references/line.md:stream",
        "references/File.md.",
    ],
)
def test_untrusted_zip_names(paths, bad):
    body = archive({**examples("hypotheses"), "hypothesis-generation/" + bad: b"x"})
    with pytest.raises(Problem):
        skill_import.submit(paths, skill_import.Request(**body))
    assert not paths.skills.exists()


def test_flat_zip_name_and_standard_metadata(paths):
    package = starters.package("critique")
    request = skill_import.Request(**archive(package.files))
    assert skill_import.submit(paths, request)["items"][0]["slug"] == package.slug
    for payload in [
        {"archive": b64(b"bad zip")},
        {"archive": "!!!"},
        archive({"x/SKILL.md": package.files["SKILL.md"]}),
        archive({"SKILL.md": b"---\nname: Bad_Name\ndescription: x\n---\nbody"}),
        archive({"SKILL.md": package.files["SKILL.md"], "nested/SKILL.md": package.files["SKILL.md"]}),
        archive({**package.files, "references/X.md": b"1", "references/x.md": b"2"}),
        archive({**package.files, "assets/huge.docx": b"0" * 4194305}),
        archive({**package.files, "agents/openai.yaml": b"policy: wrong"}),
        archive({**package.files, "scripts/sub.py": b"\x80"}),
    ]:
        with pytest.raises(Problem):
            skill_import.submit(paths, skill_import.Request(**payload))


def test_links_and_duplicate_selection_are_rejected(paths):
    linked = zipfile.ZipInfo("hypothesis-generation/assets/linked.md")
    linked.external_attr = (stat.S_IFLNK | 0o777) << 16
    body = archive({**examples("hypotheses"), linked: b"../private"})
    with pytest.raises(Problem, match="链接"):
        skill_import.submit(paths, skill_import.Request(**body))
    body = archive(examples("frame"))
    item = selection(skill_import.submit(paths, skill_import.Request(**body))["items"][0])
    with pytest.raises(Problem, match="只能选择一次"):
        skill_import.submit(paths, skill_import.Request(**body, selected=[item, item]))
