"""Unit and integration tests for boom-drill CLI commands and console stream separation."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from boom_drill.cli.app import app
from boom_drill.cli.console import (
    InterruptController,
    create_stderr_console,
    prompt_stderr_line,
    write_stdout_json,
)

CORPUS_DIR = Path("/home/self/git/boom/psychology")
ROOT_ID = "aaf30a58e9e55b7c"
CHILD_A_ID = "c6a462a14546fbbd"
CHILD_B_ID = "357e7709832db0ea"

runner = CliRunner()


def _isolated_xdg_env(tmp_path: Path) -> dict[str, str]:
    return {
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "NO_COLOR": "1",
    }


def test_console_color_env_and_stream_separation() -> None:
    buf_no_color = io.StringIO()
    c_no = create_stderr_console(env={"NO_COLOR": "1"}, file=buf_no_color)
    assert c_no.no_color is True

    buf_dumb = io.StringIO()
    c_dumb = create_stderr_console(env={"TERM": "dumb"}, file=buf_dumb)
    assert c_dumb.no_color is True

    buf_force = io.StringIO()
    c_force = create_stderr_console(
        env={"FORCE_COLOR": "1", "TERM": "xterm-256color"},
        file=buf_force,
    )
    assert c_force.no_color is False
    assert c_force.is_terminal is True

    stdout_buf = io.StringIO()
    write_stdout_json({"status": "ok", "count": 3}, stream=stdout_buf)
    parsed = json.loads(stdout_buf.getvalue())
    assert parsed == {"status": "ok", "count": 3}
    assert "\x1b[" not in stdout_buf.getvalue()

    err_buf = io.StringIO()
    in_buf = io.StringIO("my custom choice\n")
    line = prompt_stderr_line("Choose> ", stderr_stream=err_buf, stdin_stream=in_buf)
    assert line == "my custom choice"
    assert err_buf.getvalue() == "Choose> "

    with InterruptController():
        pass


def test_cli_help_lists_all_seven_commands() -> None:
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    for cmd in ("drill", "ask", "inspect", "import-corpus", "preview", "sessions", "doctor"):
        assert cmd in res.stdout


def test_cli_inspect_real_psychology_corpus(tmp_path: Path) -> None:
    res = runner.invoke(app, ["inspect", str(CORPUS_DIR), "--json"])
    assert res.exit_code == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["count"] == 3
    assert data["passed"] is True

    by_id = {item["node_id"]: item for item in data["artifacts"]}
    assert set(by_id) == {ROOT_ID, CHILD_A_ID, CHILD_B_ID}
    for item in by_id.values():
        assert item["flavor"] == "legacy_luminous"
        assert item["passed"] is True
        assert all(issue["severity"] != "error" for issue in item["issues"])
        assert len(item["prompt"]) > 20
        assert len(item["answer_markdown"]) > 1000

    assert "mothers' characteristics" in by_id[ROOT_ID]["prompt"]
    assert "father's presence" in by_id[CHILD_A_ID]["prompt"]
    assert "grandiose narcissism" in by_id[CHILD_B_ID]["prompt"]

    # Single-file inspection returns single artifact JSON object
    single = runner.invoke(
        app,
        ["inspect", str(CORPUS_DIR / f"interactive_visual_im_{ROOT_ID}.html"), "--json"],
    )
    assert single.exit_code == 0, single.stderr
    single_data = json.loads(single.stdout)
    assert single_data["node_id"] == ROOT_ID
    assert single_data["flavor"] == "legacy_luminous"

    # Missing path returns usage error (exit 2)
    bad = runner.invoke(app, ["inspect", str(tmp_path / "does_not_exist.html")])
    assert bad.exit_code == 2


def test_cli_import_corpus_and_sessions_crud(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)

    imp = runner.invoke(
        app,
        ["import-corpus", str(CORPUS_DIR), "--json"],
        env=env,
    )
    assert imp.exit_code == 0, imp.stderr
    session_data = json.loads(imp.stdout)
    session_id = session_data["session_id"]
    assert session_data["root_node_id"] == ROOT_ID
    assert set(session_data["nodes"].keys()) == {ROOT_ID, CHILD_A_ID, CHILD_B_ID}
    assert len(session_data["edges"]) == 2

    # sessions list
    listed = runner.invoke(app, ["sessions", "list", "--json"], env=env)
    assert listed.exit_code == 0, listed.stderr
    sessions_list = json.loads(listed.stdout)
    assert any(item["session_id"] == session_id for item in sessions_list)

    # sessions tree
    tree_res = runner.invoke(app, ["sessions", "tree", session_id, "--json"], env=env)
    assert tree_res.exit_code == 0, tree_res.stderr
    tree_data = json.loads(tree_res.stdout)
    assert tree_data["root_node_id"] == ROOT_ID
    assert len(tree_data["edges"]) == 2

    # sessions show (full & single node prefix)
    show_node = runner.invoke(
        app,
        ["sessions", "show", session_id, "--node", ROOT_ID[:8], "--json"],
        env=env,
    )
    assert show_node.exit_code == 0, show_node.stderr
    assert json.loads(show_node.stdout)["node_id"] == ROOT_ID

    # sessions delete
    del_res = runner.invoke(app, ["sessions", "delete", session_id, "--json"], env=env)
    assert del_res.exit_code == 0, del_res.stderr
    assert json.loads(del_res.stdout)["deleted"] is True

    listed_after = runner.invoke(app, ["sessions", "list", "--json"], env=env)
    assert listed_after.exit_code == 0
    assert all(item["session_id"] != session_id for item in json.loads(listed_after.stdout))


def test_cli_ask_replay_seed_and_relation_gate(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)

    # Single-word seed without --auto-expand emits 3 seed candidates
    cand_res = runner.invoke(
        app,
        ["ask", "narcissism", "--backend", "replay", "--corpus-dir", str(CORPUS_DIR), "--json"],
        env=env,
    )
    assert cand_res.exit_code == 0, cand_res.stderr
    cand_data = json.loads(cand_res.stdout)
    assert cand_data["outcome"] == "seed_candidates"
    assert len(cand_data["seed_expansion"]["candidates"]) == 3

    # Single-word seed with --auto-expand generates root node aaf30a58e9e55b7c
    out_dir = tmp_path / "artifacts"
    root_res = runner.invoke(
        app,
        [
            "ask",
            "narcissism",
            "--backend",
            "replay",
            "--corpus-dir",
            str(CORPUS_DIR),
            "--auto-expand",
            "--out",
            str(out_dir),
            "--json",
        ],
        env=env,
    )
    assert root_res.exit_code == 0, root_res.stderr
    root_data = json.loads(root_res.stdout)
    assert root_data["outcome"] == "generated"
    assert root_data["node"]["node_id"] == ROOT_ID
    assert 2 <= len(root_data["node"]["followups"]) <= 3
    session_id = root_data["session_id"]

    # Domain jump custom follow-up rejected via Relation Gate with cursor unchanged
    rej_res = runner.invoke(
        app,
        [
            "ask",
            "Explain how Linux namespaces isolate container processes.",
            "--backend",
            "replay",
            "--corpus-dir",
            str(CORPUS_DIR),
            "--session",
            session_id,
            "--json",
        ],
        env=env,
    )
    assert rej_res.exit_code == 0, rej_res.stderr
    rej_data = json.loads(rej_res.stdout)
    assert rej_data["outcome"] == "rejected"
    assert rej_data["cursor_node_id"] == ROOT_ID
    assert rej_data["relation_decision"]["rejection"]["rejection_code"] == "domain_jump"
    assert 2 <= len(rej_data["relation_decision"]["rejection"]["reformulation_suggestions"]) <= 3


def test_cli_doctor_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = _isolated_xdg_env(tmp_path)
    res = runner.invoke(app, ["doctor", "--json"], env=env)
    assert res.exit_code == 0, res.stderr
    report = json.loads(res.stdout)

    assert "runtime" in report
    assert report["runtime"]["is_linux"] is True
    assert "backends" in report
    for key in ("agy", "genai", "antigravity-sdk", "replay", "mock"):
        assert key in report["backends"]
    assert "xdg" in report
    assert report["xdg"]["state_dir"].startswith(str(tmp_path / "state"))
    assert "desktop" in report
    assert "recommended_backend" in report

    # Non-JSON doctor renders to stderr while keeping stdout empty
    human = runner.invoke(app, ["doctor"], env=env)
    assert human.exit_code == 0, human.stderr
    assert human.stdout == ""
    assert "boom-drill Doctor" in human.stderr


def test_cli_preview_invalid_target_exits_usage_error(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)
    res = runner.invoke(app, ["preview", "deadbeef00000000"], env=env)
    assert res.exit_code == 2
    assert res.stdout == ""
