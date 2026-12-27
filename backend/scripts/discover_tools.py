"""Inspect local MCP container images and write a reviewable catalogue. No tools are invoked."""

import argparse
import json
from pathlib import Path

from spur.research import extensions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", help="Local Docker image ID (sha256 and 64 hex digits).")
    parser.add_argument("--output", type=Path, required=True, help="A new JSON file to review before enabling it.")
    parser.add_argument("--tool", action="append", help="Include only this tool name (repeatable).")
    args = parser.parse_args()
    manifest = []
    count = 0
    for image in args.images:
        tools = []
        for spec in extensions.request(image):
            if args.tool and spec.get("name") not in args.tool:
                continue
            tool = extensions.register(image, spec)
            print(tool.id, tool.label)
            tools.append(spec)
            count += 1
        if tools:
            manifest.append({"image": image, "tools": tools})
    data = json.dumps(manifest, indent=2, ensure_ascii=False)
    if not 1 <= count <= 24 or len(data.encode()) > 256 * 1024:
        parser.error("Choose 1 to 24 tools and keep the catalogue within 256 KiB.")
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(data + "\n")


if __name__ == "__main__":
    main()
