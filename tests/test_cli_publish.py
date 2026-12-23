"""Tests for visual HTML document auto-publishing, `boom publish`, and `public/` web root."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from boom_drill.backends.base import BackendConfig
from boom_drill.backends.replay import (
    BIFURCATION_ID,
    FATHER_TRIAD_ID,
    ROOT_CORPUS_ID,
    ReplayBackend,
)
from boom_drill.cli.app import DEFAULT_PUBLIC_ROOT, app
from boom_drill.engine.orchestrator import DrillDownEngine
from boom_drill.session.store import SessionStore

CORPUS_DIR = Path("/home/self/git/boom/psychology")
EXPECTED_PSYCHOLOGY_SIZES = {
    f"interactive_visual_im_{ROOT_CORPUS_ID}.html": 205785,
    f"interactive_visual_im_{FATHER_TRIAD_ID}.html": 203866,
    f"interactive_visual_im_{BIFURCATION_ID}.html": 200561,
}

runner = CliRunner()


def _isolated_xdg_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "NO_COLOR": "1",
        "CI": "true",
    }
    env.update(extra)
    return env


def _assert_psychology_untouched() -> None:
    files = {p.name: p.stat().st_size for p in CORPUS_DIR.iterdir() if p.is_file()}
    assert files == EXPECTED_PSYCHOLOGY_SIZES


def _assert_four_visual_sections(html_text: str) -> None:
    assert 'data-section="topics"' in html_text
    assert 'data-section="prompts"' in html_text
    assert 'data-section="answers"' in html_text
    assert 'data-section="diagrams"' in html_text
    assert "section-topics" in html_text
    assert "section-prompts" in html_text
    assert "section-answers" in html_text
    assert "section-diagrams" in html_text


def test_cli_help_lists_publish_command() -> None:
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "publish" in res.stdout

    pub_help = runner.invoke(app, ["publish", "--help"])
    assert pub_help.exit_code == 0
    for flag in (
        "--out",
        "--embed",
        "--copy-diagrams",
        "--public-root",
        "--collection",
        "--title",
        "--root-id",
        "--offline-html",
        "--open",
        "--json",
    ):
        assert flag in pub_help.stdout
    assert DEFAULT_PUBLIC_ROOT.as_posix() == "public"


def test_cli_publish_psychology_linked_copy_diagrams(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)
    out_file = tmp_path / "linked" / "index.html"

    res = runner.invoke(
        app,
        [
            "publish",
            str(CORPUS_DIR),
            "--out",
            str(out_file),
            "--embed",
            "linked",
            "--copy-diagrams",
            "--json",
        ],
        env=env,
    )
    assert res.exit_code == 0, f"stderr:\n{res.stderr}\nstdout:\n{res.stdout}"
    data = json.loads(res.stdout)

    assert Path(data["output_path"]) == out_file.resolve()
    assert data["embed_mode"] == "linked"
    assert data["topic_count"] == 3
    assert len(data["topics"]) == 3
    assert len(data["diagram_files"]) == 3
    assert len(data["copied_diagrams"]) == 3

    # Verify all 3 diagram parts copied cleanly and byte-identically; psychology/ untouched
    for fname, expected_size in EXPECTED_PSYCHOLOGY_SIZES.items():
        copied = out_file.parent / fname
        assert copied.is_file()
        assert copied.stat().st_size == expected_size
        assert copied.read_bytes() == (CORPUS_DIR / fname).read_bytes()
    _assert_psychology_untouched()

    html_text = out_file.read_text(encoding="utf-8")
    _assert_four_visual_sections(html_text)
    for nid in (ROOT_CORPUS_ID, FATHER_TRIAD_ID, BIFURCATION_ID):
        assert f"interactive_visual_im_{nid}.html" in html_text
        assert f'src="./interactive_visual_im_{nid}.html"' in html_text or (
            f'src="interactive_visual_im_{nid}.html"' in html_text
        )


def test_cli_publish_psychology_linked_without_copy_uses_relpath(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)
    out_file = tmp_path / "rel_only" / "index.html"

    res = runner.invoke(
        app,
        [
            "publish",
            str(CORPUS_DIR),
            "--out",
            str(out_file),
            "--embed",
            "linked",
            "--json",
        ],
        env=env,
    )
    assert res.exit_code == 0, res.stderr
    data = json.loads(res.stdout)
    assert "copied_diagrams" not in data
    assert list(out_file.parent.glob("interactive_visual_im_*.html")) == []

    expected_rel = os.path.relpath(
        CORPUS_DIR / f"interactive_visual_im_{ROOT_CORPUS_ID}.html",
        out_file.parent.resolve(),
    )
    html_text = out_file.read_text(encoding="utf-8")
    assert expected_rel in html_text
    _assert_psychology_untouched()


def test_cli_publish_psychology_srcdoc_single_file_bundle(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)
    bundle_file = tmp_path / "bundle.html"

    res = runner.invoke(
        app,
        [
            "publish",
            str(CORPUS_DIR),
            "--out",
            str(bundle_file),
            "--embed",
            "srcdoc",
            "--offline-html",
            "--title",
            "Psychology Narcissism Visual Atlas",
            "--json",
        ],
        env=env,
    )
    assert res.exit_code == 0, f"stderr:\n{res.stderr}\nstdout:\n{res.stdout}"
    data = json.loads(res.stdout)
    assert Path(data["output_path"]) == bundle_file.resolve()
    assert data["embed_mode"] == "srcdoc"
    assert data["topic_count"] == 3
    assert len(data["diagram_files"]) == 3
    assert list(tmp_path.glob("interactive_visual_im_*.html")) == []

    html_text = bundle_file.read_text(encoding="utf-8")
    _assert_four_visual_sections(html_text)
    assert "Psychology Narcissism Visual Atlas" in html_text
    head_section = html_text.split("</head>", 1)[0]
    assert "fonts.googleapis.com" not in head_section
    assert html_text.count("srcdoc=") >= 3
    assert "mothers&#x27; characteristics" in html_text or "mothers' characteristics" in html_text
    assert "father&#x27;s presence" in html_text or "father's presence" in html_text
    assert "grandiose narcissism" in html_text
    _assert_psychology_untouched()


def test_cli_publish_single_file_and_never_overwrites_diagram_part(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)
    work_dir = tmp_path / "single"
    work_dir.mkdir()
    src_copy = work_dir / f"interactive_visual_im_{ROOT_CORPUS_ID}.html"
    orig_bytes = (CORPUS_DIR / f"interactive_visual_im_{ROOT_CORPUS_ID}.html").read_bytes()
    src_copy.write_bytes(orig_bytes)

    # Default output path for single file -> <stem>_document.html
    res = runner.invoke(app, ["publish", str(src_copy), "--json"], env=env)
    assert res.exit_code == 0, res.stderr
    data = json.loads(res.stdout)
    expected_out = work_dir / f"interactive_visual_im_{ROOT_CORPUS_ID}_document.html"
    assert Path(data["output_path"]) == expected_out.resolve()
    assert data["topic_count"] == 1
    assert expected_out.is_file()
    assert src_copy.read_bytes() == orig_bytes

    # Refuses to overwrite interactive_visual_im_*.html
    bad = runner.invoke(
        app,
        ["publish", str(src_copy), "--out", str(src_copy)],
        env=env,
    )
    assert bad.exit_code == 2
    assert src_copy.read_bytes() == orig_bytes


def test_cli_publish_saved_session_and_import_corpus_auto_document(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)

    imp = runner.invoke(app, ["import-corpus", str(CORPUS_DIR), "--json"], env=env)
    assert imp.exit_code == 0, imp.stderr
    imp_data = json.loads(imp.stdout)
    session_id = imp_data["session_id"]
    auto_doc = Path(imp_data["document_path"])
    assert auto_doc.is_file()
    assert auto_doc.name == "index.html"
    assert CORPUS_DIR.resolve() not in auto_doc.resolve().parents
    _assert_four_visual_sections(auto_doc.read_text(encoding="utf-8"))
    _assert_psychology_untouched()

    out_file = tmp_path / "session_pub" / "session.html"
    pub = runner.invoke(
        app,
        [
            "publish",
            session_id,
            "--out",
            str(out_file),
            "--copy-diagrams",
            "--json",
        ],
        env=env,
    )
    assert pub.exit_code == 0, pub.stderr
    pub_data = json.loads(pub.stdout)
    assert Path(pub_data["output_path"]) == out_file.resolve()
    assert pub_data["topic_count"] == 3
    assert len(pub_data["copied_diagrams"]) == 3
    assert out_file.is_file()
    _assert_four_visual_sections(out_file.read_text(encoding="utf-8"))


def test_cli_drill_and_ask_automatically_compile_visual_documents(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)
    drill_dir = tmp_path / "drill"

    # Drill: seed rank 1 -> child 1 -> bridged custom follow-up -> quit
    scripted = "\n".join(
        [
            "1",
            "1",
            "c",
            (
                "Which therapeutic interventions dismantle the false self forged under "
                "maternal conditional regard?"
            ),
            "q",
        ]
    ) + "\n"

    drill_res = runner.invoke(
        app,
        [
            "drill",
            "narcissism",
            "--backend",
            "replay",
            "--corpus-dir",
            str(CORPUS_DIR),
            "--out-dir",
            str(drill_dir),
            "--no-preview",
            "--json",
        ],
        input=scripted,
        env=env,
    )
    assert drill_res.exit_code == 0, f"stderr:\n{drill_res.stderr}\nstdout:\n{drill_res.stdout}"
    assert "Visual Diagram Part:" in drill_res.stderr
    assert "Compiled Visual Document:" in drill_res.stderr

    drill_session = json.loads(drill_res.stdout)
    assert len(drill_session["nodes"]) == 3

    diagram_parts = sorted(drill_dir.glob("interactive_visual_im_*.html"))
    assert len(diagram_parts) == 3
    compiled_doc = drill_dir / "index.html"
    assert compiled_doc.is_file()
    doc_html = compiled_doc.read_text(encoding="utf-8")
    _assert_four_visual_sections(doc_html)
    for node_id in drill_session["nodes"]:
        assert f"interactive_visual_im_{node_id}.html" in doc_html

    # `boom inspect` on a directory with both diagram parts and index.html succeeds cleanly
    inspect_res = runner.invoke(app, ["inspect", str(drill_dir), "--json"], env=env)
    assert inspect_res.exit_code == 0, inspect_res.stderr
    assert json.loads(inspect_res.stdout)["count"] == 3

    # `boom ask` also writes both the diagram part and index.html and reports document_path
    ask_dir = tmp_path / "ask"
    ask_res = runner.invoke(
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
            str(ask_dir),
            "--json",
        ],
        env=env,
    )
    assert ask_res.exit_code == 0, ask_res.stderr
    ask_data = json.loads(ask_res.stdout)
    assert Path(ask_data["artifact_path"]).is_file()
    assert Path(ask_data["document_path"]) == ask_dir / "index.html"
    assert (ask_dir / "index.html").is_file()
    assert "Visual Diagram Part:" in ask_res.stderr
    assert "Compiled Visual Document:" in ask_res.stderr
    _assert_four_visual_sections((ask_dir / "index.html").read_text(encoding="utf-8"))


def test_cli_publish_public_root_and_multi_collection_portal(tmp_path: Path) -> None:
    env = _isolated_xdg_env(tmp_path)
    public_dir = tmp_path / "public"

    # 1. Publish psychology/ into public/psychology/ + rebuild public/index.html
    pub_res = runner.invoke(
        app,
        [
            "publish",
            str(CORPUS_DIR),
            "--public-root",
            str(public_dir),
            "--collection",
            "psychology",
            "--json",
        ],
        env=env,
    )
    assert pub_res.exit_code == 0, f"stderr:\n{pub_res.stderr}\nstdout:\n{pub_res.stdout}"
    pub_data = json.loads(pub_res.stdout)
    assert pub_data["collection"] == "psychology"
    assert Path(pub_data["output_path"]) == (public_dir / "psychology" / "index.html").resolve()
    assert Path(pub_data["public_index_path"]) == (public_dir / "index.html").resolve()
    assert len(pub_data["copied_diagrams"]) == 3

    for fname, expected_size in EXPECTED_PSYCHOLOGY_SIZES.items():
        copied = public_dir / "psychology" / fname
        assert copied.is_file()
        assert copied.stat().st_size == expected_size
    _assert_psychology_untouched()

    portal_html = (public_dir / "index.html").read_text(encoding="utf-8")
    assert "psychology/index.html" in portal_html

    # 2. Auto-publish a second collection via `boom ask --public-root ... --collection ...`
    ask_res = runner.invoke(
        app,
        [
            "ask",
            "narcissism",
            "--backend",
            "replay",
            "--corpus-dir",
            str(CORPUS_DIR),
            "--auto-expand",
            "--public-root",
            str(public_dir),
            "--collection",
            "narcissism-live",
            "--json",
        ],
        env=env,
    )
    assert ask_res.exit_code == 0, ask_res.stderr
    ask_data = json.loads(ask_res.stdout)
    assert Path(ask_data["document_path"]) == public_dir / "narcissism-live" / "index.html"
    assert Path(ask_data["public_index_path"]) == public_dir / "index.html"
    live_part = public_dir / "narcissism-live" / f"interactive_visual_im_{ROOT_CORPUS_ID}.html"
    assert live_part.is_file()

    # Portal index now catalogs BOTH collections!
    updated_portal = (public_dir / "index.html").read_text(encoding="utf-8")
    assert "psychology/index.html" in updated_portal
    assert "narcissism-live/index.html" in updated_portal

    # 3. BOOM_PUBLIC_ROOT env var works when --out is omitted
    env_pub = _isolated_xdg_env(tmp_path, BOOM_PUBLIC_ROOT=str(public_dir))
    env_res = runner.invoke(
        app,
        ["publish", str(CORPUS_DIR), "--collection", "psych-env", "--json"],
        env=env_pub,
    )
    assert env_res.exit_code == 0, env_res.stderr
    assert (public_dir / "psych-env" / "index.html").is_file()

    # 4. Unsafe collection slug rejected cleanly with exit code 2
    bad_slug = runner.invoke(
        app,
        ["publish", str(CORPUS_DIR), "--public-root", str(public_dir), "--collection", "../escape"],
        env=env,
    )
    assert bad_slug.exit_code == 2


def test_store_write_session_document_modes(tmp_path: Path) -> None:
    store = SessionStore(state_dir=tmp_path / "state", data_dir=tmp_path / "data")
    backend = ReplayBackend(BackendConfig(backend="replay", corpus_dir=CORPUS_DIR))
    engine = DrillDownEngine(backend, store)
    session = engine.import_corpus_session(CORPUS_DIR)

    # Default auto-compiled document exists in session artifacts dir
    default_doc = store.document_path(session.session_id)
    assert default_doc.is_file()

    # Explicit write_session_document in srcdoc + offline_html mode
    bundle_dir = tmp_path / "doc_out"
    written = store.write_session_document(
        session,
        out_dir=bundle_dir,
        embed_mode="srcdoc",
        filename="report.html",
        title="Custom Session Document",
        offline_html=True,
    )
    assert written == bundle_dir / "report.html"
    html_text = written.read_text(encoding="utf-8")
    assert "Custom Session Document" in html_text
    head_section = html_text.split("</head>", 1)[0]
    assert "fonts.googleapis.com" not in head_section
    assert html_text.count("srcdoc=") >= 3
    _assert_four_visual_sections(html_text)


def test_main_entrypoint_propagates_nonzero_exit_codes(tmp_path: Path) -> None:
    """Verify real POSIX main() entry point exits with code 2 on usage/safety errors."""
    env = {**os.environ, **_isolated_xdg_env(tmp_path)}

    # 1. Refusing to overwrite interactive_visual_im_*.html must exit 2
    bad_out = tmp_path / f"interactive_visual_im_{ROOT_CORPUS_ID}.html"
    proc_overwrite = subprocess.run(
        [
            sys.executable,
            "-m",
            "boom_drill.cli.app",
            "publish",
            str(CORPUS_DIR),
            "--out",
            str(bad_out),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc_overwrite.returncode == 2
    assert proc_overwrite.stdout == ""
    assert "Refusing to overwrite" in proc_overwrite.stderr
    assert not bad_out.exists()

    # 2. Invalid --embed value must exit 2
    proc_embed = subprocess.run(
        [
            sys.executable,
            "-m",
            "boom_drill.cli.app",
            "publish",
            str(CORPUS_DIR),
            "--embed",
            "bogus",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc_embed.returncode == 2
    assert proc_embed.stdout == ""
    assert "Invalid --embed" in proc_embed.stderr
