"""Verify observed HTTP responses against the repository's versioned OpenAPI."""

import re
from functools import lru_cache
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

DOCS = Path(__file__).resolve().parents[2] / "docs"
SPEC = yaml.safe_load((DOCS / "contracts/m1-01.openapi.yaml").read_text(encoding="utf-8"))
ROUTES = {
    re.compile(re.sub(r"\{[^}]+\}", r"[^/]+", path)): operations
    for path, operations in SPEC["paths"].items()
}


@lru_cache
def validator(name):
    schema = {"$ref": f"#/components/schemas/{name}", "components": SPEC["components"]}
    return Draft202012Validator(schema)


def validate_response(response):
    """HTTPX response hook. Covers errors as well as the successful round trip."""
    request = response.request
    paths = [ops for pattern, ops in ROUTES.items() if pattern.fullmatch(request.url.path)]
    assert len(paths) == 1
    operation = paths[0][request.method.lower()]
    status = str(response.status_code)
    assert status in operation["responses"], (operation["operationId"], status)
    contract = operation["responses"][status]
    if "$ref" in contract:
        contract = SPEC["components"]["responses"][contract["$ref"].split("/")[-1]]
    for header, rule in contract.get("headers", {}).items():
        if rule.get("required"):
            assert response.headers[header] == rule["schema"]["const"]
    media = response.headers["content-type"].split(";", 1)[0]
    schema = contract["content"][media]["schema"]
    response.read()
    if media == "application/octet-stream":
        assert 1 <= len(response.content) <= 1024 * 1024
    else:
        validator(schema["$ref"].split("/")[-1]).validate(response.json())
