"""Discovery never asks a model a question or exposes the CLI's account output."""

import os
import subprocess
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, Mock

import pytest

from spur import antigravity, codex, native, wire, worker
from spur.config import DEFAULT_MODELS, model_option
from spur.db import Problem
from spur.worker import Connections


@pytest.mark.parametrize("name", ["codex", "agy"])
def test_not_installed_is_distinct_from_missing_profile(paths, monkeypatch, name):
    monkeypatch.setattr(wire, "cli_path", lambda name: None)
    conn = Connections(paths)
    conn.inspect(name)
    check = conn.snapshot()[name]
    assert check["state"] == "missing" and name in check["error"]
    assert not check["models"] and not paths.codex.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows user installation")
@pytest.mark.parametrize("name, folder", [("codex", "Programs/OpenAI/Codex/bin"), ("agy", "agy/bin")])
def test_discover_installation_before_explorer_refreshes_path(paths, monkeypatch, name, folder):
    monkeypatch.setattr(wire.shutil, "which", lambda _: None)
    monkeypatch.setenv("LOCALAPPDATA", str(paths.root))
    target = paths.root / folder / f"{name}.exe"
    target.parent.mkdir(parents=True)
    target.touch()
    assert wire.executable(name) == str(target)


def test_personal_codex_status_never_replaces_spur_authorization(paths, monkeypatch):
    monkeypatch.setattr(wire, "cli_path", lambda name: name)
    monkeypatch.setattr(Path, "home", lambda: paths.root)
    (paths.root / ".codex").mkdir()
    run = Mock(return_value=subprocess.CompletedProcess([], 0, b"account@example.org", b"private"))
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("OPENAI_API_KEY", "private")
    conn = Connections(paths)
    conn.inspect("codex")
    check = conn.snapshot()["codex"]
    assert check["state"] == "login" and check["personal_signed_in"]
    assert run.call_args.args == (["codex", "login", "status"],)
    env = run.call_args.kwargs["env"]
    assert "OPENAI_API_KEY" not in env and "CODEX_HOME" not in env
    assert "example.org" not in str(check) and "private" not in str(check)
    assert not paths.codex.exists()


def test_agy_signed_out_never_starts_acp(paths, monkeypatch):
    monkeypatch.setattr(wire, "cli_path", lambda name: name)
    run = Mock(return_value=subprocess.CompletedProcess([], 1, b"sensitive", b"Not signed in"))
    monkeypatch.setattr(subprocess, "run", run)
    rpc = Mock()
    monkeypatch.setattr(antigravity, "Connection", rpc)
    conn = Connections(paths)
    conn.inspect("agy")
    check = conn.snapshot()["agy"]
    assert check["state"] == "login" and "登录" in check["error"]
    assert "sensitive" not in str(check)
    assert run.call_args.args == (["agy", "login", "--status"],)
    assert run.call_args.kwargs["stdin"] == subprocess.DEVNULL
    rpc.assert_not_called()


@pytest.mark.parametrize(
    "message, state", [("Authentication required", "login"), ("quota exceeded", "error")]
)
def test_old_agy_falls_back_to_acp_without_leaking_details(paths, monkeypatch, message, state):
    monkeypatch.setattr(antigravity, "login_status", lambda *_: None)
    rpc = MagicMock()
    rpc.call.side_effect = [
        {"protocolVersion": 1},
        wire.RpcFailure("session/new", {"message": message + " PRIVATE"}),
    ]
    monkeypatch.setattr(
        antigravity, "Connection", MagicMock(return_value=MagicMock(__enter__=lambda _: rpc))
    )
    conn = Connections(paths)
    conn.inspect("agy")
    check = conn.snapshot()["agy"]
    assert check["state"] == state and "PRIVATE" not in str(check)
    if state == "login":
        assert "session/new" not in str(check)
    assert [c.args[0] for c in rpc.call.call_args_list] == ["initialize", "session/new"]


def test_agy_keeps_supported_alternative_when_high_unavailable(paths, monkeypatch):
    monkeypatch.setattr(antigravity, "login_status", lambda *_: True)
    monkeypatch.setattr(antigravity, "verify_session", lambda *_: None)
    rpc = MagicMock()
    rpc.call.side_effect = [
        {"protocolVersion": 1},
        {
            "sessionId": "test",
            "configOptions": [
                {"id": "mode", "currentValue": "default"},
                {
                    "id": "model",
                    "currentValue": DEFAULT_MODELS["agy"],
                    "options": [{"value": DEFAULT_MODELS["agy"]}, {"value": "available"}],
                },
                {"id": "thought_level", "options": [{"value": "low"}]},
            ],
        },
    ]
    monkeypatch.setattr(
        antigravity, "Connection", MagicMock(return_value=MagicMock(__enter__=lambda _: rpc))
    )
    check = antigravity.inspect(paths)
    assert [o["id"] for o in check["models"]] == ["available"]
    assert check["suggested"] == "available"


def test_catalog_only_suggests_valid_reported_ids():
    def option(key):
        return model_option("agy", key, "provider name")

    with pytest.raises(wire.ConnectionIssue) as err:
        native.catalog([option(""), option("bad id"), option("a" * 121)])
    assert err.value.state == "no_models"
    choices = [option("one"), option("two"), option("one")]
    assert len(native.catalog(choices)["models"]) == 2
    assert native.catalog(choices, "two")["suggested"] == "two"
    assert native.catalog(choices, "unavailable")["suggested"] == "one"
    choices.append(option(DEFAULT_MODELS["agy"]))
    assert native.catalog(choices, "two")["suggested"] == DEFAULT_MODELS["agy"]


def test_codex_suggests_the_account_default_with_its_supported_effort():
    rpc = Mock()
    rpc.call.return_value = {
        "data": [
            {"id": "hidden", "hidden": True, "isDefault": True},
            {"id": "second"},
            {
                "id": "account-model",
                "isDefault": True,
                "supportedReasoningEfforts": [{"reasoningEffort": "medium"}],
            },
        ]
    }
    check = native.catalog(codex.models(rpc))
    assert check["suggested"] == "account-model" and check["models"][0]["effort"] == "medium"
    assert len(check["models"]) == 2


def test_ordinary_chat_can_use_a_verified_model_before_terminal_probe(paths, monkeypatch):
    probing = Event()
    finish = Event()

    def inspect(paths, on_models):
        data = {**native.catalog([model_option("codex", "available", "A")]), "terminal": [], "error": ""}
        on_models(data)
        probing.set()
        assert finish.wait(5)
        return {**data, "terminal_error": "工具不可用"}

    monkeypatch.setattr(codex, "inspect", inspect)
    conn = Connections(paths)
    conn.refresh("codex")
    assert probing.wait(3)
    job = Mock(member={"model": "available", "runtime": "codex", "terminal": "off"}, tools=[])
    job.stopping.return_value = False
    try:
        early = conn.snapshot()["codex"]
        assert early["state"] == "ready" and not early["checking"] and early["checking_tools"]
        conn.validate(job)
        assert not conn.ready["codex"].is_set()
        job.member["terminal"] = "read"
        job.stopping.return_value = True
        with pytest.raises(InterruptedError):
            conn.validate(job)
    finally:
        finish.set()
    assert conn.ready["codex"].wait(3)
    assert conn.snapshot()["codex"]["state"] == "ready"
    with pytest.raises(Problem, match="工具不可用"):
        conn.validate(job)


def test_auth_failure_during_use_invalidates_stale_catalog(paths, monkeypatch):
    conn = Connections(paths)
    conn.checks["agy"] = {"state": "ready", "models": [{"id": "test"}], "terminal": []}
    conn.ready["agy"].set()
    monkeypatch.setattr(worker, "prepare_files", lambda *_: (paths.root, []))
    monkeypatch.setattr(worker.resources, "prepare_skills", lambda *_: None)
    monkeypatch.setattr(
        antigravity, "run", Mock(side_effect=wire.RpcFailure("session/new", {"code": -32000}))
    )
    job = Mock(
        member={"model": "test", "runtime": "agy", "terminal": "off", "environment": "standard"},
        tools=[],
    )
    job.stopping.return_value = False
    with pytest.raises(Problem, match="登录"):
        conn.execute(job)
    check = conn.snapshot()["agy"]
    assert check["state"] == "login" and check["models"] == []
