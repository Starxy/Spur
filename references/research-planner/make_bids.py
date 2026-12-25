"""建立用于模拟外部提案的合成案例。拒绝覆盖现有文件。"""

import json
import sys
from pathlib import Path

from fixtures import example

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("用法：python make_bids.py my-bids.json")
    x = example("conflict")
    x["bids"] = [
        {"tool": "drop_pattern", "groups": ["甲"], "proposer": "局部核查员"},
        {"tool": "drop_pattern", "groups": ["甲", "乙"], "proposer": "反方研究员"},
    ]
    with Path(sys.argv[1]).open("x", encoding="utf-8") as f:
        print(json.dumps(x, ensure_ascii=False, indent=2), file=f)
