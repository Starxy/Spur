"""Fixed local subsets. Only Question crosses the model boundary, never an answer key."""

import hashlib
from dataclasses import dataclass

from .public_sources import SOURCES

# Each split is frozen before the first run. IFEval uses the authors' keys.
# Physics uses zero-based indices, numeric single answers, no external figures.
# BBH uses a stable permutation independent of the targets or model outputs.
WRITING = {
    "base": (1242, 1069, 1300, 1305, 1325, 142, 1512, 3281, 3326, 3386, 3415, 3518),
    "reserve": (1508, 163, 3350, 3376, 3709, 371),
}
PHYSICS = {
    "base": {"fund": (10, 11, 17, 24, 39, 58), "mechanics": (1, 3, 7, 13, 24, 29)},
    "reserve": {"fund": (5, 21, 29, 45, 53, 64), "mechanics": (10, 12, 14, 17, 23, 41)},
}
BBH = ("logical", "scheduling", "counting", "multistep")
GROUPS = ("ifeval", "bbh", "scibench")


@dataclass(frozen=True)
class Question:
    id: str
    group: str
    text: str

    @property
    def fingerprint(self):
        return hashlib.sha256(self.text.encode()).hexdigest()


def permutation(name, size):
    def rank(i):
        return hashlib.sha256(f"spur-general-v1:{name}:{i}".encode()).digest()

    return sorted(range(size), key=rank)


def tasks(cache, split, groups=GROUPS):
    """Return issued prompts and grading data in two separate, keyed objects."""
    if split not in WRITING or set(groups).difference(GROUPS):
        raise ValueError("未知题组或划分。")
    prompts, keys = {}, {}

    def add(name, n, text, group, key):
        q = Question(f"{name}-{n}", group, text)
        if q.id in prompts or not text.strip():
            raise ValueError(f"重复或空题目 {q.id}")
        prompts[q.id] = q
        keys[q.id] = key

    if "ifeval" in groups:
        data = SOURCES["ifeval"].read(cache)
        by_id = {d["key"]: d for d in data}
        if len(data) != len(by_id):
            raise ValueError("原始指令编号重复。")
        for n in WRITING[split]:
            item = by_id[n]
            rules = list(zip(item["instruction_id_list"], item["kwargs"], strict=True))
            add("ifeval", n, item["prompt"], "ifeval", {"kind": "rules", "rules": rules})
    if "bbh" in groups:
        for name in BBH:
            data = SOURCES[name].read(cache)
            order = permutation(name, len(data))
            choice = name in ("logical", "scheduling")
            spec = "option label in parentheses, such as (A)" if choice else "integer"
            for n in order[:3] if split == "base" else order[3:6]:
                item = data[n]
                text = item["input"].strip() + f"\nReturn only the {spec}. Do not add an explanation."
                kind = "option" if choice else "integer"
                add(name, n, text, "bbh", {"kind": kind, "target": item["target"]})
    if "scibench" in groups:
        for name, indices in PHYSICS[split].items():
            data = SOURCES[name].read(cache)
            for n in indices:
                item = data[n]
                unit = item["unit"].strip()
                scale = f" in the following units: {unit}" if unit else " (dimensionless)"
                text = (
                    item["problem_text"].strip() + f"\nReport the requested numerical value{scale}. "
                    "Return only a single decimal number, optionally using e notation, "
                    "without units, explanation or rounding to an integer unless exact."
                )
                add(name, n, text, "scibench", {"kind": "number", "target": item["answer_number"]})
    return prompts, keys
