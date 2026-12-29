import hashlib

import pytest

from benchmark.public_sources import SOURCES, Source


def test_public_inputs_are_pinned_and_refuse_drift(tmp_path):
    assert len({v.path.split("/")[-1] for v in SOURCES.values()}) == len(SOURCES)
    assert all(len(v.commit) == 40 and len(v.sha256) == 64 for v in SOURCES.values())
    raw = b'{"examples":[{"input":"x","target":"y"}]}'
    path = tmp_path / "tiny.json"
    fixture = Source("example/demo", "1" * 40, "set/tiny.json", hashlib.sha256(raw).hexdigest())
    with pytest.raises(FileNotFoundError):
        fixture.read(tmp_path)
    path.write_bytes(raw)
    assert fixture.read(tmp_path) == [{"input": "x", "target": "y"}]
    path.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="校验失败"):
        fixture.read(tmp_path, fetch=True)
    assert path.read_bytes() == raw + b" "
