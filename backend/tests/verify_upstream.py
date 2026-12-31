"""Compare every distributed file with its pinned public GitHub tree, without executing it."""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

from spur import starters


def tree(source, cached):
    commit = source["commit"]
    if cached:
        data = json.loads(cached.read_bytes())
    else:
        url = f"https://api.github.com/repos/{source['repo']}/git/trees/{commit}?recursive=1"
        request = urllib.request.Request(url, headers={"User-Agent": "Spur-upstream-verification"})
        with urllib.request.urlopen(request, timeout=45) as response:
            data = json.load(response)
    if data["truncated"] or data["sha"] != commit:
        raise ValueError(f"Incomplete or unexpected tree for {source['repo']}")
    return {obj["path"]: obj["sha"] for obj in data["tree"] if obj["type"] == "blob"}


def compare(files, expected):
    if files.keys() != expected.keys():
        raise ValueError(f"Different files: {sorted(files.keys() ^ expected.keys())}")
    for name, content in files.items():
        blob = b"blob %d\0" % len(content) + content
        if hashlib.sha1(blob, usedforsecurity=False).hexdigest() != expected[name]:
            raise ValueError(f"Changed file: {name}")


def verify(cached):
    trees = {
        name: tree(src, cached / f"{name}-tree.json" if cached else None)
        for name, src in starters.LOCK["sources"].items()
    }
    for name, source in starters.LOCK["sources"].items():
        missing = set(source.get("external_references", ())) - trees[name].keys()
        if missing:
            raise ValueError(f"Unknown upstream references in {name}: {sorted(missing)}")
    total = 0
    for key, spec in starters.STARTERS.items():
        bundle = starters.package(key)
        source = starters.LOCK["sources"][spec["source"]]
        remote = trees[spec["source"]]
        prefix = source["directory"] + bundle.slug + "/"
        original = {p[len(prefix) :]: sha for p, sha in remote.items() if p.startswith(prefix)}
        license_file = source["license"]
        compare(bundle.files, {**original, license_file: remote[license_file]})
        total += len(original)
        print(f"OK {bundle.slug}: {len(original)} original files + {license_file}")

    root = Path(__file__).parents[1] / "third_party/kdense"
    tests = {
        p: sha
        for p, sha in trees["kdense"].items()
        if p in {"LICENSE.md", "tests/conftest.py"}
        or p.startswith(
            ("tests/_contract/", "tests/hypothesis-generation/", "tests/scientific-brainstorming/")
        )
    }
    compare(
        {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}, tests
    )
    print(
        f"Verified {total} skill files, {len(starters.STARTERS)} licenses "
        f"and {len(tests)} test files incl. license"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trees", type=Path, help="Offline GitHub responses named <source>-tree.json")
    verify(parser.parse_args().trees)
