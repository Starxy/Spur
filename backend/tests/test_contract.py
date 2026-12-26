"""A12 · The checked-in OpenAPI and R17 records are the acceptance oracle."""

from hashlib import sha256
import json

from openapi_spec_validator import validate

from .contract import SPEC, validator
from .support import R17, example


def test_a12_openapi_routes_and_all_examples(application):
    validate(SPEC)
    generated = application.openapi()

    def operations(doc):
        return {
            (path, verb, operation["operationId"], status)
            for path, methods in doc["paths"].items()
            for verb, operation in methods.items() if verb != "parameters"
            for status in operation["responses"] if status.startswith("2")
        }

    assert operations(generated) == operations(SPEC)
    assert {op[2] for op in operations(SPEC)} == {
        "registerArtifact", "readArtifact", "createAnalysis", "getTask", "recentTasks", "requestDiagnosis",
    }
    assert SPEC["security"] == [{"bearerAuth": []}]
    samples = {
        "Artifact": "artifact", "CreateAnalysis": "create", "Accepted": "accepted",
        "Task": "ready", "Error": "conflict",
    }

    def embedded(node):
        if isinstance(node, dict):
            if "example" in node and "schema" in node:
                yield node["schema"]["$ref"].split("/")[-1], node["example"]
            for item in node.values():
                yield from embedded(item)
        elif isinstance(node, list):
            for item in node:
                yield from embedded(item)

    assert dict(embedded(SPEC)) == {name: example(file) for name, file in samples.items()}
    for name, file in samples.items():
        data = example(file)
        validator(name).validate(data)
        assert not validator(name).is_valid(data | {"unexpected": True})
    assert not validator("CreateAnalysis").is_valid(example("bad-inputs"))
    for change in (
        {"state": "Done"}, {"revision": 2}, {"ruleRevision": "coverage/v2"},
        {"waitingFor": ["agent"]}, {"report": {}},
    ):
        assert not validator("ReadyTask").is_valid(example("ready") | change)
    for bad_id in ("", ".tmp", "X" * 65, "id\n", "中文"):
        assert not validator("Id").is_valid(bad_id)
    for path, record in json.loads((R17 / "file-digests.json").read_text(encoding="utf-8")).items():
        data = (R17 / path).read_bytes()
        assert record == {"bytes": len(data), "sha256": sha256(data).hexdigest()}
