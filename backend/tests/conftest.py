import pytest

from spur.config import Paths
from spur.db import init
from spur.models import Chat, Member
from spur.service import create_chat, save_member


@pytest.fixture
def paths(tmp_path):
    p = Paths(tmp_path, tmp_path / "profile")
    p.prepare()
    init(p.database)
    return p


@pytest.fixture
def person(paths):
    return save_member(
        paths.database,
        Member(name="方差", role="方法复核", runtime="codex", model="synthetic", terminal="read"),
    )


@pytest.fixture
def chat_id(paths, person):
    return create_chat(paths.database, Chat(member_id=person["id"]))["id"]
