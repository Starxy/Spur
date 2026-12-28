from unittest.mock import Mock

import pytest

from spur import antigravity, codex
from spur.config import Paths
from spur.db import Problem
from spur.wire import environment


def test_minimal_windows_environment(monkeypatch):
    monkeypatch.setenv("SYSTEMDRIVE", "C:")
    monkeypatch.setenv("HTTP_PROXY", "http://localhost:1111")
    monkeypatch.setenv("HTTPS_PROXY", "http://test:example@127.0.0.1:1111")
    for key in (
        "OPENAI_API_KEY",
        "CODEX_HOME",
        "CODEX_SQLITE_HOME",
        "SPUR_TICKET",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
    ):
        monkeypatch.setenv(key, "test-only")
    env = environment()
    assert env["SYSTEMDRIVE"] == "C:"
    assert env["HTTP_PROXY"] == "http://localhost:1111"
    assert "HTTPS_PROXY" not in env
    assert "test-only" not in env.values()


def test_personal_profile_and_wrong_handshake_are_rejected(paths, monkeypatch):
    paths.codex.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(paths.codex))
    with pytest.raises(Problem):
        codex.profile_env(paths)
    monkeypatch.delenv("CODEX_HOME")
    with pytest.raises(Problem):
        codex.profile_env(Paths(paths.root, paths.root.home() / ".codex"))
    with pytest.raises(Problem):
        codex.profile_env(Paths(paths.root, paths.root.home() / ".codex" / "other"))
    (paths.codex / "config.toml").write_text('sqlite_home = "another-profile"')
    with pytest.raises(Problem):
        codex.profile_env(paths)
    rpc = Mock()
    rpc.call.return_value = {"codexHome": str(paths.root / "other")}
    with pytest.raises(Problem):
        codex.initialize(rpc, paths)
    assert rpc.call.call_count == 1 and rpc.call.call_args.args[0] == "initialize"
    rpc.notify.assert_not_called()


def test_named_policy_no_legacy_override(paths):
    paths.codex.mkdir()
    cwd = paths.root / "test"
    cwd.mkdir()
    for mode in ("off", "read", "write"):
        args, env, flags = codex.command(paths, cwd, mode)
        assert env["CODEX_HOME"] == str(paths.codex)
        assert 'default_permissions="spur"' in args and not any(
            x.startswith("sandbox_mode") for x in args
        )
        assert "permissions.spur.network.enabled=false" in args and 'approval_policy="never"' in args
        rules = next(x for x in args if x.startswith("permissions.spur.filesystem="))
        assert '":root"="deny"' in rules and '":workspace_roots"="read"' in rules
        assert ('="write"' in rules) == (mode == "write")
        assert flags["shell_tool"] == (mode != "off")
        assert not flags["multi_agent"] and not flags["plugins"] and not flags["memories"]


def test_policy_must_match_actual_runtime(paths):
    cwd = paths.root
    sandbox = {
        "type": "workspaceWrite",
        "networkAccess": False,
        "excludeTmpdirEnvVar": True,
        "excludeSlashTmp": True,
        "writableRoots": [str(cwd / "outputs")],
    }
    valid = {
        "activePermissionProfile": {"id": "spur", "extends": None},
        "approvalPolicy": "never",
        "modelProvider": "openai",
        "cwd": str(cwd),
        "sandbox": sandbox,
    }
    codex.verify_policy(valid, cwd, "write")
    for override in [
        {"activePermissionProfile": None},
        {"approvalPolicy": "on-request"},
        {"modelProvider": "external"},
        {"cwd": str(cwd.parent)},
        {"instructionSources": ["other"]},
        {"sandbox": {**sandbox, "networkAccess": True}},
        {"sandbox": {**sandbox, "excludeTmpdirEnvVar": False}},
        {"sandbox": {**sandbox, "writableRoots": [str(cwd), str(cwd / "outputs")]}},
    ]:
        with pytest.raises(Problem):
            codex.verify_policy({**valid, **override}, cwd, "write")
    with pytest.raises(Problem):
        codex.verify_policy(valid, cwd, "read")


def test_antigravity_specific_permission():
    raw = {"ServerName": "spur", "ToolName": "read_material", "Arguments": {"id": "test"}}
    params = {
        "sessionId": "mine",
        "toolCall": {"name": "call_mcp_tool", "rawInput": raw, "args": raw},
        "options": [
            {"kind": "allow_once", "optionId": "allow"},
            {"kind": "reject_once", "optionId": "reject"},
        ],
    }
    assert antigravity.permission(params, "mine")[0]
    assert not antigravity.permission(params, "other")[0]
    assert not antigravity.permission(params, None)[0]
    for name in ("ServerName", "ToolName"):
        other = {**raw, name: "unregistered"}
        request = {**params, "toolCall": {**params["toolCall"], "rawInput": other, "args": other}}
        allowed, result = antigravity.permission(request, "mine")
        assert not allowed and result["outcome"]["optionId"] == "reject"
    allowed, result = antigravity.permission(
        {**params, "options": [{"kind": "allow_always", "optionId": "yes"}]}, "mine"
    )
    assert not allowed and result["outcome"]["outcome"] == "cancelled"


def test_antigravity_private_profile_and_session_confirmation(paths, monkeypatch):
    account = paths.root / "system-user"
    monkeypatch.setenv("USERPROFILE", str(account))
    profile = paths.root / "agy-profile"
    profile.mkdir()
    env = antigravity.profile_env(profile)
    assert env["USERPROFILE"] == str(account)
    assert all(
        str(paths.root / "agy-home") in env[k]
        for k in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "HOME")
    )
    args = antigravity.command(profile)
    assert args[args.index("--gemini-dir") + 1] == str(profile)
    assert "--process-per-session" in args and "--include-default-customizations=false" in args
    with pytest.raises(Problem):
        antigravity.profile_env(paths.root.home() / ".gemini" / "antigravity")
    with pytest.raises(Problem):
        antigravity.verify_session(profile, "missing")
    folder = profile / "antigravity-cli" / "conversations"
    folder.mkdir(parents=True)
    (folder / "mine.db").touch()
    antigravity.verify_session(profile, "mine")
    for sid in (None, "../mine", "mine.db", ""):
        with pytest.raises(Problem):
            antigravity.verify_session(profile, sid)
    import os

    os.link(folder / "mine.db", paths.root / "outside.db")
    with pytest.raises(Problem):
        antigravity.verify_session(profile, "mine")
    with pytest.raises(Problem):
        antigravity.profile_env(profile)


def test_team_permissions_never_generalize_to_personal_tools():
    raw = {"ServerName": "spur", "ToolName": "submit_result", "Arguments": {}}
    params = {
        "sessionId": "mine",
        "toolCall": {"name": "call_mcp_tool", "rawInput": raw, "args": raw},
        "options": [{"kind": "allow_once", "optionId": "ok"}, {"kind": "reject_once", "optionId": "no"}],
    }
    assert not antigravity.permission(params, "mine")[0]
    assert antigravity.permission(params, "mine", ["submit_result"])[0]
    assert not antigravity.permission(params, "other", ["submit_result"])[0]
    raw["ServerName"] = "other"
    assert not antigravity.permission(params, "mine", ["submit_result"])[0]
