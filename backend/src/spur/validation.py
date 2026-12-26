"""Identifiers and text are checked exactly as supplied, without normalization."""

import re
from typing import Annotated

from pydantic import AfterValidator, Field

from spur.errors import Failure

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def identifier(value: str) -> str:
    if not ID.fullmatch(value):
        raise Failure("invalid_request")
    return value


def nonblank(value: str) -> str:
    if not value.strip() or "\0" in value:
        raise ValueError("invalid text")
    value.encode("utf-8")
    return value


Identifier = Annotated[str, AfterValidator(identifier)]
Question = Annotated[str, Field(max_length=2000), AfterValidator(nonblank)]
Source = Annotated[str, Field(max_length=120), AfterValidator(nonblank)]
