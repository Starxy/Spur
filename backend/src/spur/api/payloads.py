"""Decode the wire format once, before repeated field names can be lost."""

import json
import logging
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field
from python_multipart.multipart import MultipartParser, parse_options_header

from spur.diagnosis import LOG_LINE_LIMIT
from spur.errors import Failure
from spur.materials import Upload
from spur.tasks import Analysis
from spur.validation import KEY, Identifier


def key(request: Request) -> str:
    values = request.headers.getlist("idempotency-key")
    if len(values) != 1 or not KEY.fullmatch(values[0]):
        raise Failure("invalid_request")
    return values[0]


def require_media(request: Request, expected: bytes) -> dict[bytes, bytes]:
    encodings = request.headers.getlist("content-encoding")
    if encodings and [value.lower() for value in encodings] != ["identity"]:
        raise Failure("unsupported_media")
    values = request.headers.getlist("content-type")
    if len(values) > 1:
        raise Failure("invalid_request")
    media, params = parse_options_header(values[0] if values else None)
    if media != expected or params.get(b"charset", b"utf-8").lower() != b"utf-8":
        raise Failure("unsupported_media")
    return params


def unique_fields(pairs: list[tuple]) -> dict:
    values = {}
    for name, value in pairs:
        if name in values:
            raise Failure("invalid_request")
        values[name] = value
    return values


def analysis(request: Request, data: bytes) -> tuple[str, Analysis]:
    require_media(request, b"application/json")
    body = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    return key(request), Analysis.model_validate(body)


class DiagnosisApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    consent: Literal["one_local_request", "one_model_request"]
    modelBinding: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    revision: int = Field(ge=2)
    generation: int = Field(ge=1)
    logRev: Identifier
    first: int = Field(ge=1)
    last: int = Field(ge=1, le=1048576)


def approval(request: Request, data: bytes) -> DiagnosisApproval:
    require_media(request, b"application/json")
    try:
        body = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
        result = DiagnosisApproval.model_validate(body)
    except (ValueError, RecursionError):
        raise Failure("invalid_request") from None
    if not 0 <= result.last - result.first < LOG_LINE_LIMIT:
        raise Failure("invalid_request")
    return result


class UploadForm:
    """Keep parts as bytes. A filename only identifies a file part, never a path."""

    def __init__(self):
        self.parts: dict[bytes, bytearray] = {}
        self.field = bytearray()
        self.value = bytearray()
        self.name = None
        self.complete = False

    def header_field(self, data, start, end):
        self.field.extend(data[start:end])

    def header_value(self, data, start, end):
        self.value.extend(data[start:end])

    def header_end(self):
        if self.field.lower() == b"content-disposition":
            disposition, params = parse_options_header(bytes(self.value))
            name = params.get(b"name")
            if (
                self.name is not None or disposition != b"form-data"
                or name not in (b"kind", b"source", b"file") or name in self.parts
                or (name == b"file") != (b"filename" in params)
            ):
                raise Failure("invalid_request")
            self.name = name
        self.field.clear()
        self.value.clear()

    def headers_finished(self):
        if self.name is None:
            raise Failure("invalid_request")
        self.parts[self.name] = bytearray()

    def part_data(self, data, start, end):
        part = self.parts[self.name]
        if self.name == b"file" and len(part) + end - start > 1024 * 1024:
            raise Failure("too_large")
        part.extend(data[start:end])

    def part_end(self):
        self.name = None

    def end(self):
        self.complete = True

    def decode(self, boundary: bytes, data: bytes) -> Upload:
        if not boundary:
            raise Failure("invalid_request")
        parser = MultipartParser(boundary, {
            "on_header_field": self.header_field,
            "on_header_value": self.header_value,
            "on_header_end": self.header_end,
            "on_headers_finished": self.headers_finished,
            "on_part_data": self.part_data,
            "on_part_end": self.part_end,
            "on_end": self.end,
        })
        # Parser diagnostics can contain client-supplied header fragments.
        parser.logger = logging.Logger("spur.multipart", level=logging.CRITICAL + 1)
        parser.write(data)
        parser.finalize()
        if not self.complete or len(self.parts) != 3:
            raise Failure("invalid_request")
        return Upload(
            kind=self.parts[b"kind"].decode("utf-8"),
            source=self.parts[b"source"].decode("utf-8"),
            data=bytes(self.parts[b"file"]),
        )


def upload(request: Request, data: bytes) -> tuple[str, Upload]:
    params = require_media(request, b"multipart/form-data")
    content = UploadForm().decode(params.get(b"boundary", b""), data)
    return key(request), content
