"""Pinned public evaluation inputs. No native calls, submissions or imports from downloaded code."""

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen


@dataclass(frozen=True)
class Source:
    repository: str
    commit: str
    path: str
    sha256: str

    @property
    def url(self):
        return f"https://raw.githubusercontent.com/{self.repository}/{self.commit}/{self.path}"

    def verify(self, data):
        if hashlib.sha256(data).hexdigest() != self.sha256:
            raise ValueError(f"校验失败，请检查题库版本。{self.path}")

    def read(self, cache: Path, fetch=False):
        dest = cache / Path(self.path).name
        if dest.is_file():
            raw = dest.read_bytes()
            self.verify(raw)
        elif fetch:
            with urlopen(self.url, timeout=30) as stream:
                raw = stream.read(8 * 1024 * 1024)
            self.verify(raw)
            cache.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as output:
                output.write(raw)
        else:
            raise FileNotFoundError(f"缺少 {dest}，请先用 benchmark.public_sources --fetch 获取原题。")
        if dest.suffix == ".jsonl":
            return [json.loads(line) for line in raw.splitlines()]
        data = json.loads(raw)
        return data["examples"] if isinstance(data, dict) else data


SOURCES = {
    "ifeval": Source(
        "google-research/google-research",
        "b58316bfe718ba898b4a6f332624186b17140061",
        "instruction_following_eval/data/input_data.jsonl",
        "67ffeee0fcb87c317c5b08a2de85557b4a7e96ada6178aa645b4954fe4b53d49",
    ),
    "logical": Source(
        "suzgunmirac/BIG-Bench-Hard",
        "9ee07bd481feebf959a6b59d61ea57bdcf30964d",
        "bbh/logical_deduction_seven_objects.json",
        "2896c7e3482eea318dd37bcc370d24ec3cc91e8374c1784287b5dbd38a529e33",
    ),
    "scheduling": Source(
        "suzgunmirac/BIG-Bench-Hard",
        "9ee07bd481feebf959a6b59d61ea57bdcf30964d",
        "bbh/temporal_sequences.json",
        "92a1189faaa84aacc4c405aaa13f13f48c2992eb884772eedb622505252baef5",
    ),
    "counting": Source(
        "suzgunmirac/BIG-Bench-Hard",
        "9ee07bd481feebf959a6b59d61ea57bdcf30964d",
        "bbh/object_counting.json",
        "8acef14dbbdd40d2326ef7755750b6b5fe919fef06276af1bab3f1c297f022ff",
    ),
    "multistep": Source(
        "suzgunmirac/BIG-Bench-Hard",
        "9ee07bd481feebf959a6b59d61ea57bdcf30964d",
        "bbh/multistep_arithmetic_two.json",
        "c9d5a6433c9b78256422a15c78463949c8bec8d85607aa28b52d7234ad4a8595",
    ),
    "fund": Source(
        "mandyyyyii/scibench",
        "e14e0ca3d3db0f02928a18d435b9c3d15656a7c5",
        "dataset/original/fund.json",
        "d6b90173970bfa5ed04355c77731c5a28921a0224a0fb7240817f6cb18ea3790",
    ),
    "mechanics": Source(
        "mandyyyyii/scibench",
        "e14e0ca3d3db0f02928a18d435b9c3d15656a7c5",
        "dataset/original/class.json",
        "113f73bf829e73ed4ab7ccb97a3a8cc50531075ebdb13e5421d62230a96e239a",
    ),
}

CACHE = Path(__file__).resolve().parents[2] / "local" / "public-benchmarks"


def main():
    parser = argparse.ArgumentParser(
        description="核对公开题库。只读数据，不运行仓库中的代码或调用模型。"
    )
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--fetch", action="store_true", help="下载本机缺少的固定版本数据文件")
    parser.add_argument("--tasks", nargs="+", choices=tuple(SOURCES), default=list(SOURCES))
    args = parser.parse_args()
    for name in args.tasks:
        source = SOURCES[name]
        entries = source.read(args.cache, args.fetch)
        print(name, len(entries), source.commit[:12], source.sha256[:12])


if __name__ == "__main__":
    main()
