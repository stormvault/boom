"""Typer CLI entry point for boom-drill (`boom` and `boom-drill`)."""

from __future__ import annotations

import asyncio
import contextlib
import importlib.metadata
import os
import platform
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

import click
import typer

from boom_drill.backends.agy_cli import AgyCliBackend
from boom_drill.backends.antigravity_sdk import AntigravitySdkBackend
from boom_drill.backends.base import (
    BackendConfig,
    BackendRegistry,
    BoomDrillError,
    NeonBackend,
    auto_select_backend,
)
from boom_drill.backends.genai_api import GenAIBackend
from boom_drill.backends.mock import MockBackend
from boom_drill.backends.replay import ReplayBackend
from boom_drill.cli.console import (
    EXIT_OK,
    EXIT_RUNTIME_ERROR,
    EXIT_SIGINT,
    EXIT_SIGTERM,
    EXIT_USAGE_ERROR,
    InterruptController,
    SigTermInterrupt,
    create_stderr_console,
    handle_broken_pipe,
    prompt_stderr_line,
    write_stdout_json,
    write_stdout_line,
)
from boom_drill.cli.render import (
    render_action_menu,
    render_doctor_report,
    render_inspection_reports,
    render_node_presentation,
    render_publish_summary,
    render_relation_rejection,
    render_seed_candidates,
    render_session_list,
    render_session_tree,
)
from boom_drill.corpus.parser import FILENAME_RE, parse_artifact_file
from boom_drill.engine.orchestrator import DrillDownEngine
from boom_drill.html.document import (
    entries_from_artifacts,
    entries_from_session,
    render_artifacts_document,
    render_session_document,
)
from boom_drill.html.validator import validate_artifact_html
from boom_drill.linux.credentials import resolve_gemini_credentials, scrub_secrets
from boom_drill.linux.fs import atomic_write_bytes, atomic_write_text
from boom_drill.linux.xdg import cache_dir, config_dir, data_dir, runtime_dir, state_dir
from boom_drill.models.domain import ExplorationNode, ExplorationSession, ParsedArtifact
from boom_drill.preview.browser import can_open_browser, detect_browser_launcher, open_in_browser
from boom_drill.preview.server import PreviewServer
from boom_drill.session.store import (
    DEFAULT_PUBLIC_ROOT,
    SessionStore,
    build_collection_summary,
    rebuild_public_root_index,
    resolve_public_root,
    sanitize_collection_slug,
    validate_collection_slug,
)

_SESSION_ID_RE = re.compile(r"^[0-9a-f]{16}$")

app = typer.Typer(
    name="boom",
    help=(
        "Interactive HTML/SVG diagram drill-down CLI powered by Gemini 4 Neon (XHIGH) "
        "on modern Linux."
    ),
    no_args_is_help=True,
    add_completion=False,
)

sessions_app = typer.Typer(
    name="sessions",
    help="Inspect, visualize, and manage saved exploration DAG sessions.",
    add_completion=False,
)
app.add_typer(sessions_app, name="sessions")


def _default_corpus_dir() -> Path | None:
    candidates = [
        Path.cwd() / "psychology",
        Path(__file__).resolve().parents[3] / "psychology",
    ]
    for candidate in candidates:
        if candidate.is_dir() and any(candidate.glob("interactive_visual_im_*.html")):
            return candidate
    return None


def _build_backend(
    backend_name: str,
    *,
    corpus_dir: Path | None = None,
) -> NeonBackend:
    resolved_corpus = corpus_dir if corpus_dir is not None else _default_corpus_dir()
    config = BackendConfig(
        backend=backend_name,
        corpus_dir=resolved_corpus,
    )
    if backend_name == "auto":
        return auto_select_backend(config)
    return BackendRegistry().create(backend_name, config)


def _package_version(dist_name: str) -> str | None:
    try:
        return importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _version_tuple(version_str: str | None) -> tuple[int, ...]:
    if not version_str:
        return ()
    parts: list[int] = []
    for piece in version_str.split("."):
        digits = re.match(r"^(\d+)", piece)
        if not digits:
            break
        parts.append(int(digits.group(1)))
    return tuple(parts)


def _resolve_node_prefix(session: ExplorationSession, token: str) -> str | None:
    cleaned = token.strip().lower()
    if not cleaned:
        return None
    if cleaned == "root" and session.root_node_id:
        return session.root_node_id
    if cleaned in session.nodes:
        return cleaned
    matches = [nid for nid in session.nodes if nid.startswith(cleaned)]
    if len(matches) == 1:
        return matches[0]
    return None


def _session_summary_dict(session: ExplorationSession) -> dict[str, Any]:
    return {
        "session_id": session.session_id,
        "domain": session.thematic_envelope.domain if session.thematic_envelope else None,
        "core_phenomenon": (
            session.thematic_envelope.core_phenomenon if session.thematic_envelope else None
        ),
        "root_node_id": session.root_node_id,
        "cursor_node_id": session.cursor_node_id,
        "node_count": len(session.nodes),
        "edge_count": len(session.edges),
        "updated_at": session.updated_at.isoformat(),
    }


def _collect_session_summaries(store: SessionStore) -> list[dict[str, Any]]:
    raw_items = store.list_sessions()
    summaries: list[dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, ExplorationSession):
            summaries.append(_session_summary_dict(item))
        elif isinstance(item, dict):
            summaries.append(dict(item))
        elif hasattr(item, "model_dump"):
            summaries.append(item.model_dump(mode="json"))
        elif isinstance(item, str):
            try:
                loaded = store.load(item)
                summaries.append(_session_summary_dict(loaded))
            except Exception:
                summaries.append({"session_id": item})
    return summaries


def _update_or_start_preview(
    preview_server: PreviewServer | None,
    session: ExplorationSession,
    *,
    open_browser: bool,
    force_open: bool,
    stderr_console: Any,
) -> tuple[PreviewServer, str]:
    started_now = False
    if preview_server is None:
        preview_server = PreviewServer(port=0)
        preview_server.start()
        started_now = True
    preview_server.register_session(session)
    url = preview_server.url_for(session.cursor_node_id)
    if started_now or force_open:
        launch = open_in_browser(url, no_open=not open_browser, print_url=False)
        if not launch.opened and force_open:
            stderr_console.print(f"[dim]Browser launch skipped: {launch.reason}[/dim]")
    return preview_server, url


async def _run_drill_loop(
    *,
    prompt_or_word: str | None,
    backend_name: str,
    corpus_dir: Path | None,
    out_dir: Path | None,
    public_root: Path | None,
    collection: str | None,
    auto_expand: bool,
    offline_html: bool,
    preview: bool,
    open_browser: bool,
    resume: str | None,
    max_depth: int | None,
    json_output: bool,
) -> int:
    stderr_console = create_stderr_console()
    try:
        validated_collection = (
            validate_collection_slug(collection) if collection is not None else None
        )
    except ValueError as exc:
        stderr_console.print(f"[red]{exc}[/red]")
        return EXIT_USAGE_ERROR

    effective_public_root = resolve_public_root(
        public_root,
        collection=validated_collection,
        use_env_default=(out_dir is None),
    )

    store = SessionStore()
    backend = _build_backend(backend_name, corpus_dir=corpus_dir)
    engine = DrillDownEngine(
        backend,
        store,
        out_dir=out_dir,
        offline_html=offline_html,
        public_root=effective_public_root,
        collection_slug=validated_collection,
    )
    preview_server: PreviewServer | None = None
    last_doc_path: Path | None = None
    last_pub_index_path: Path | None = None

    try:
        if resume:
            session = store.load(resume)
            if session.cursor_node_id is None and session.root_node_id is not None:
                session.cursor_node_id = session.root_node_id
            if session.cursor_node_id is None or session.cursor_node_id not in session.nodes:
                stderr_console.print(f"[red]Session {resume} has no active cursor node.[/red]")
                return EXIT_RUNTIME_ERROR
            current_node = session.nodes[session.cursor_node_id]
            existing_doc = store.document_path(session.session_id, out_dir=out_dir)
            if existing_doc.is_file():
                last_doc_path = existing_doc
            preview_url: str | None = None
            if preview:
                preview_server, preview_url = _update_or_start_preview(
                    preview_server,
                    session,
                    open_browser=open_browser,
                    force_open=False,
                    stderr_console=stderr_console,
                )
            render_node_presentation(
                stderr_console,
                current_node,
                preview_url=preview_url,
                document_path=last_doc_path,
                public_index_path=last_pub_index_path,
            )
        else:
            session = engine.create_session()
            raw_input = prompt_or_word
            if not raw_input:
                raw_input = prompt_stderr_line("Enter a starting word or domain prompt: ")
                if raw_input is None or not raw_input.strip():
                    return EXIT_OK
                raw_input = raw_input.strip()

            result = await engine.start_root(session, raw_input, auto_expand=auto_expand)

            while result.outcome == "seed_candidates" and result.seed_expansion is not None:
                render_seed_candidates(stderr_console, result.seed_expansion)
                choice = prompt_stderr_line("Select framing [1-3], [c] custom, or [q] quit: ")
                if choice is None:
                    return EXIT_OK
                choice_clean = choice.strip().lower()
                if choice_clean in {"q", "quit", "exit"}:
                    return EXIT_OK
                if choice_clean in {"1", "2", "3"}:
                    result = await engine.confirm_seed_selection(
                        session,
                        result.seed_expansion,
                        selected_rank=int(choice_clean),
                        raw_seed_input=raw_input,
                    )
                elif choice_clean == "c":
                    custom_root = prompt_stderr_line("Enter your custom root prompt: ")
                    if custom_root is None or not custom_root.strip():
                        continue
                    result = await engine.confirm_seed_selection(
                        session,
                        result.seed_expansion,
                        custom_framing=custom_root.strip(),
                        raw_seed_input=raw_input,
                    )
                else:
                    stderr_console.print(
                        "[yellow]Invalid choice. Enter 1, 2, 3, c, or q.[/yellow]"
                    )

            if result.outcome != "generated" or result.node is None:
                stderr_console.print("[red]Root generation did not produce a node.[/red]")
                return EXIT_RUNTIME_ERROR

            last_doc_path = result.document_path
            last_pub_index_path = result.public_index_path
            preview_url = None
            if preview:
                preview_server, preview_url = _update_or_start_preview(
                    preview_server,
                    session,
                    open_browser=open_browser,
                    force_open=False,
                    stderr_console=stderr_console,
                )
            render_node_presentation(
                stderr_console,
                result.node,
                validation_report=result.validation_report,
                preview_url=preview_url,
                document_path=last_doc_path,
                public_index_path=last_pub_index_path,
            )

        # Main AWAIT_NEXT_ACTION loop
        while True:
            assert session.cursor_node_id is not None
            cursor_node: ExplorationNode = session.nodes[session.cursor_node_id]

            if max_depth is not None and cursor_node.depth >= max_depth:
                stderr_console.print(
                    f"[dim]Reached --max-depth={max_depth}. Ending drill-down session "
                    f"{session.session_id}.[/dim]"
                )
                break

            render_action_menu(stderr_console, cursor_node)
            action = prompt_stderr_line("Next action ([1-3]/c/t/p/q): ")
            if action is None:
                break
            raw_action = action.strip()
            lower_action = raw_action.lower()

            if not raw_action:
                continue
            if lower_action in {"q", "quit", "exit"}:
                break

            if lower_action.isdigit():
                idx = int(lower_action)
                if 1 <= idx <= len(cursor_node.followups):
                    step_result = await engine.select_followup(session, idx)
                    if step_result.node is not None:
                        last_doc_path = step_result.document_path or last_doc_path
                        last_pub_index_path = (
                            step_result.public_index_path or last_pub_index_path
                        )
                        preview_url = None
                        if preview or preview_server is not None:
                            preview_server, preview_url = _update_or_start_preview(
                                preview_server,
                                session,
                                open_browser=open_browser,
                                force_open=False,
                                stderr_console=stderr_console,
                            )
                        render_node_presentation(
                            stderr_console,
                            step_result.node,
                            validation_report=step_result.validation_report,
                            preview_url=preview_url,
                            document_path=last_doc_path,
                            public_index_path=last_pub_index_path,
                        )
                else:
                    stderr_console.print(
                        "[yellow]Choose a suggestion between 1 and "
                        f"{len(cursor_node.followups)}.[/yellow]"
                    )
                continue

            if lower_action == "c" or lower_action.startswith("c "):
                custom_prompt = raw_action[2:].strip() if len(raw_action) > 2 else ""
                if not custom_prompt:
                    entered = prompt_stderr_line("Custom follow-up prompt: ")
                    if entered is None:
                        break
                    custom_prompt = entered.strip()
                if not custom_prompt:
                    continue

                step_result = await engine.submit_custom_followup(session, custom_prompt)
                if step_result.outcome == "rejected" and step_result.relation_decision is not None:
                    render_relation_rejection(stderr_console, step_result.relation_decision)
                elif step_result.outcome == "generated" and step_result.node is not None:
                    last_doc_path = step_result.document_path or last_doc_path
                    last_pub_index_path = step_result.public_index_path or last_pub_index_path
                    preview_url = None
                    if preview or preview_server is not None:
                        preview_server, preview_url = _update_or_start_preview(
                            preview_server,
                            session,
                            open_browser=open_browser,
                            force_open=False,
                            stderr_console=stderr_console,
                        )
                    render_node_presentation(
                        stderr_console,
                        step_result.node,
                        validation_report=step_result.validation_report,
                        preview_url=preview_url,
                        document_path=last_doc_path,
                        public_index_path=last_pub_index_path,
                    )
                continue

            if lower_action == "t" or lower_action.startswith("t "):
                inline_target = raw_action[2:].strip() if len(raw_action) > 2 else ""
                render_session_tree(stderr_console, session)
                if not inline_target:
                    if len(session.nodes) <= 1:
                        stderr_console.print("[dim]Only the root node exists so far.[/dim]")
                        continue
                    entered_target = prompt_stderr_line(
                        "Backtrack to node ID (or 'root', blank to stay): "
                    )
                    if entered_target is None:
                        break
                    inline_target = entered_target.strip()
                if not inline_target:
                    continue
                resolved_id = _resolve_node_prefix(session, inline_target)
                if resolved_id is None:
                    stderr_console.print(
                        f"[yellow]No unique node matched '{inline_target}'.[/yellow]"
                    )
                    continue
                target_node = engine.backtrack(session, resolved_id)
                preview_url = None
                if preview or preview_server is not None:
                    preview_server, preview_url = _update_or_start_preview(
                        preview_server,
                        session,
                        open_browser=open_browser,
                        force_open=False,
                        stderr_console=stderr_console,
                    )
                stderr_console.print(
                    f"[green]Cursor moved to {target_node.node_id} "
                    f"({target_node.diagram_meta.title}).[/green]"
                )
                render_node_presentation(
                    stderr_console,
                    target_node,
                    preview_url=preview_url,
                    document_path=last_doc_path,
                    public_index_path=last_pub_index_path,
                )
                continue

            if lower_action == "p":
                preview_server, preview_url = _update_or_start_preview(
                    preview_server,
                    session,
                    open_browser=open_browser,
                    force_open=True,
                    stderr_console=stderr_console,
                )
                stderr_console.print(f"[bold green]Preview URL:[/bold green] {preview_url}")
                continue

            stderr_console.print(
                "[yellow]Unknown action. Use 1..3, c, t, p, or q.[/yellow]"
            )

        if json_output:
            write_stdout_json(session.model_dump(mode="json"))
        return EXIT_OK
    finally:
        if preview_server is not None:
            preview_server.stop()
        await backend.aclose()


@app.command("drill")
def drill_command(
    prompt_or_word: Annotated[
        str | None,
        typer.Argument(help="Initial single word or full domain prompt."),
    ] = None,
    backend: Annotated[
        str,
        typer.Option("--backend", help="Backend: auto|agy|genai|antigravity-sdk|replay|mock."),
    ] = "auto",
    corpus_dir: Annotated[
        Path | None,
        typer.Option("--corpus-dir", help="Corpus directory for --backend replay."),
    ] = None,
    out_dir: Annotated[
        Path | None,
        typer.Option(
            "--out-dir",
            help="Directory where generated visual diagram parts and index.html are saved.",
        ),
    ] = None,
    public_root: Annotated[
        Path | None,
        typer.Option(
            "--public-root",
            help=(
                "Optional web server public root directory (e.g. public/; overrides "
                "BOOM_PUBLIC_ROOT) to auto-publish this exploration."
            ),
        ),
    ] = None,
    collection: Annotated[
        str | None,
        typer.Option(
            "--collection",
            help="Optional collection slug under --public-root (defaults to topic/session slug).",
        ),
    ] = None,
    auto_expand: Annotated[
        bool,
        typer.Option(
            "--auto-expand/--no-auto-expand",
            help="Automatically choose Rank 1 when expanding a single-word seed.",
        ),
    ] = False,
    offline_html: Annotated[
        bool,
        typer.Option(
            "--offline-html/--no-offline-html",
            help="Emit strictly air-gapped HTML (no external font requests).",
        ),
    ] = False,
    preview: Annotated[
        bool,
        typer.Option(
            "--preview/--no-preview",
            help="Automatically serve each diagram on a local loopback preview server.",
        ),
    ] = False,
    open_browser: Annotated[
        bool,
        typer.Option(
            "--open/--no-open",
            help="Launch xdg-open automatically when previewing on a desktop session.",
        ),
    ] = True,
    resume: Annotated[
        str | None,
        typer.Option("--resume", help="Resume an existing 16-hex session ID."),
    ] = None,
    max_depth: Annotated[
        int | None,
        typer.Option(
            "--max-depth",
            min=0,
            help="Stop automatically once cursor reaches this depth.",
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit final session JSON to stdout on exit."),
    ] = False,
) -> None:
    """Launch an interactive multi-step diagram drill-down exploration session."""
    exit_code = asyncio.run(
        _run_drill_loop(
            prompt_or_word=prompt_or_word,
            backend_name=backend,
            corpus_dir=corpus_dir,
            out_dir=out_dir,
            public_root=public_root,
            collection=collection,
            auto_expand=auto_expand,
            offline_html=offline_html,
            preview=preview,
            open_browser=open_browser,
            resume=resume,
            max_depth=max_depth,
            json_output=json_output,
        )
    )
    if exit_code != EXIT_OK:
        raise typer.Exit(code=exit_code)


async def _run_ask(
    *,
    prompt_or_word: str,
    backend_name: str,
    corpus_dir: Path | None,
    session_id: str | None,
    parent_id: str | None,
    auto_expand: bool,
    offline_html: bool,
    out_path: Path | None,
    public_root: Path | None,
    collection: str | None,
    json_output: bool,
) -> int:
    stderr_console = create_stderr_console()
    try:
        validated_collection = (
            validate_collection_slug(collection) if collection is not None else None
        )
    except ValueError as exc:
        stderr_console.print(f"[red]{exc}[/red]")
        return EXIT_USAGE_ERROR

    effective_public_root = resolve_public_root(
        public_root,
        collection=validated_collection,
        use_env_default=(out_path is None),
    )

    store = SessionStore()
    backend = _build_backend(backend_name, corpus_dir=corpus_dir)

    out_dir: Path | None = None
    explicit_file_out: Path | None = None
    if out_path is not None:
        if out_path.suffix.lower() == ".html":
            explicit_file_out = out_path
            out_dir = out_path.parent
        else:
            out_dir = out_path

    engine = DrillDownEngine(
        backend,
        store,
        out_dir=out_dir,
        offline_html=offline_html,
        public_root=effective_public_root,
        collection_slug=validated_collection,
    )

    try:
        if session_id:
            session = store.load(session_id)
            if parent_id:
                resolved_parent = _resolve_node_prefix(session, parent_id)
                if resolved_parent is None:
                    stderr_console.print(
                        f"[red]Parent node '{parent_id}' not found in session {session_id}.[/red]"
                    )
                    return EXIT_USAGE_ERROR
                engine.backtrack(session, resolved_parent)

            if session.cursor_node_id is None:
                stderr_console.print(f"[red]Session {session_id} has no cursor node.[/red]")
                return EXIT_RUNTIME_ERROR

            cursor = session.nodes[session.cursor_node_id]
            matched_idx: int | None = None
            norm_input = " ".join(prompt_or_word.split()).lower()
            for idx, fu in enumerate(cursor.followups, start=1):
                if " ".join(fu.prompt.split()).lower() == norm_input:
                    matched_idx = idx
                    break

            if matched_idx is not None:
                result = await engine.select_followup(session, matched_idx)
            else:
                result = await engine.submit_custom_followup(session, prompt_or_word)
        else:
            session = engine.create_session()
            result = await engine.start_root(session, prompt_or_word, auto_expand=auto_expand)

        if result.outcome == "seed_candidates" and result.seed_expansion is not None:
            if json_output:
                write_stdout_json(
                    {
                        "outcome": "seed_candidates",
                        "session_id": session.session_id,
                        "seed_expansion": result.seed_expansion.model_dump(mode="json"),
                    }
                )
            else:
                render_seed_candidates(stderr_console, result.seed_expansion)
                stderr_console.print(
                    "[dim]Re-run with --auto-expand to select Rank 1 automatically.[/dim]"
                )
            return EXIT_OK

        if result.outcome == "rejected" and result.relation_decision is not None:
            render_relation_rejection(stderr_console, result.relation_decision)
            if json_output:
                write_stdout_json(
                    {
                        "outcome": "rejected",
                        "session_id": session.session_id,
                        "cursor_node_id": session.cursor_node_id,
                        "relation_decision": result.relation_decision.model_dump(mode="json"),
                    }
                )
            return EXIT_OK

        if result.outcome == "generated" and result.node is not None:
            saved_path = Path(result.node.diagram_meta.artifact_path)
            doc_path = result.document_path
            if (
                explicit_file_out is not None
                and explicit_file_out.resolve() != saved_path.resolve()
            ):
                explicit_file_out.parent.mkdir(parents=True, exist_ok=True)
                if doc_path is not None and explicit_file_out.resolve() == doc_path.resolve():
                    doc_path = store.write_session_document(
                        session,
                        out_dir=out_dir,
                        filename="session_document.html",
                        offline_html=offline_html,
                    )
                atomic_write_text(explicit_file_out, saved_path.read_text(encoding="utf-8"))
                saved_path = explicit_file_out

            render_node_presentation(
                stderr_console,
                result.node,
                validation_report=result.validation_report,
                document_path=doc_path,
                public_index_path=result.public_index_path,
            )
            if json_output:
                ask_payload: dict[str, Any] = {
                    "outcome": "generated",
                    "session_id": session.session_id,
                    "artifact_path": str(saved_path),
                    "document_path": str(doc_path) if doc_path is not None else None,
                    "node": result.node.model_dump(mode="json"),
                    "validation_report": (
                        result.validation_report.model_dump(mode="json")
                        if result.validation_report is not None
                        else None
                    ),
                }
                if result.public_index_path is not None:
                    ask_payload["public_index_path"] = str(result.public_index_path)
                write_stdout_json(ask_payload)
            else:
                write_stdout_line(str(saved_path))
            return EXIT_OK

        stderr_console.print("[red]No output produced.[/red]")
        return EXIT_RUNTIME_ERROR
    finally:
        await backend.aclose()


@app.command("ask")
def ask_command(
    prompt_or_word: Annotated[
        str,
        typer.Argument(help="Single word, root prompt, or follow-up prompt."),
    ],
    backend: Annotated[
        str,
        typer.Option("--backend", help="Backend: auto|agy|genai|antigravity-sdk|replay|mock."),
    ] = "auto",
    corpus_dir: Annotated[
        Path | None,
        typer.Option("--corpus-dir", help="Corpus directory for --backend replay."),
    ] = None,
    session: Annotated[
        str | None,
        typer.Option("--session", help="Existing 16-hex session ID to extend."),
    ] = None,
    parent: Annotated[
        str | None,
        typer.Option("--parent", help="Optional parent node ID within --session."),
    ] = None,
    auto_expand: Annotated[
        bool,
        typer.Option(
            "--auto-expand/--no-auto-expand",
            help="Automatically select Rank 1 if input is a single-word seed.",
        ),
    ] = False,
    offline_html: Annotated[
        bool,
        typer.Option(
            "--offline-html/--no-offline-html",
            help="Emit strictly air-gapped HTML (no external font requests).",
        ),
    ] = False,
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Output file (.html) or directory path."),
    ] = None,
    public_root: Annotated[
        Path | None,
        typer.Option(
            "--public-root",
            help=(
                "Optional web server public root directory (e.g. public/; overrides "
                "BOOM_PUBLIC_ROOT) to auto-publish this exploration."
            ),
        ),
    ] = None,
    collection: Annotated[
        str | None,
        typer.Option(
            "--collection",
            help="Optional collection slug under --public-root (defaults to topic/session slug).",
        ),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit structured JSON output to stdout."),
    ] = False,
) -> None:
    """Execute a single non-interactive diagram generation or follow-up step."""
    exit_code = asyncio.run(
        _run_ask(
            prompt_or_word=prompt_or_word,
            backend_name=backend,
            corpus_dir=corpus_dir,
            session_id=session,
            parent_id=parent,
            auto_expand=auto_expand,
            offline_html=offline_html,
            out_path=out,
            public_root=public_root,
            collection=collection,
            json_output=json_output,
        )
    )
    if exit_code != EXIT_OK:
        raise typer.Exit(code=exit_code)


@app.command("inspect")
def inspect_command(
    path: Annotated[
        Path,
        typer.Argument(help="Path to an interactive HTML file or directory of artifacts."),
    ],
    strict: Annotated[
        bool,
        typer.Option("--strict", help="Treat validation warnings as failures."),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit structured JSON inspection output to stdout."),
    ] = False,
) -> None:
    """Parse and validate one or more boom-drill / Luminous HTML artifacts."""
    stderr_console = create_stderr_console()

    try:
        exists = path.exists()
    except OSError as exc:
        stderr_console.print(f"[red]Cannot access path {path}: {exc}[/red]")
        raise typer.Exit(code=EXIT_USAGE_ERROR) from exc

    if not exists:
        stderr_console.print(f"[red]Path does not exist: {path}[/red]")
        raise typer.Exit(code=EXIT_USAGE_ERROR)

    targets: list[Path]
    if path.is_file():
        targets = [path]
    elif path.is_dir():
        diagram_targets = sorted(
            p for p in path.glob("interactive_visual_im_*.html") if p.is_file()
        )
        targets = (
            diagram_targets
            if diagram_targets
            else sorted(p for p in path.glob("*.html") if p.is_file())
        )
        if not targets:
            stderr_console.print(f"[red]No .html files found in directory: {path}[/red]")
            raise typer.Exit(code=EXIT_USAGE_ERROR)
    else:
        stderr_console.print(f"[red]Unsupported path: {path}[/red]")
        raise typer.Exit(code=EXIT_USAGE_ERROR)

    results: list[dict[str, Any]] = []
    all_passed = True

    for html_path in targets:
        raw_html = html_path.read_text(encoding="utf-8")
        parsed = parse_artifact_file(html_path)
        report = validate_artifact_html(
            raw_html,
            expected_flavor=parsed.flavor,
            artifact_path=str(html_path),
        )
        has_warnings = any(issue.severity == "warning" for issue in report.issues)
        strict_passed = report.passed and (not strict or not has_warnings)
        if not strict_passed:
            all_passed = False

        results.append(
            {
                "artifact_path": str(html_path.resolve()),
                "filename": parsed.filename,
                "node_id": parsed.node_id,
                "flavor": parsed.flavor.value,
                "title": parsed.title,
                "topology": parsed.topology.value,
                "viewbox": parsed.viewbox,
                "prompt": parsed.prompt,
                "answer_markdown": parsed.answer_markdown,
                "answer_anatomy": parsed.answer_anatomy.model_dump(mode="json"),
                "control_labels": parsed.control_labels,
                "byte_size": parsed.byte_size,
                "sha256": parsed.sha256,
                "passed": report.passed,
                "strict_passed": strict_passed,
                "issues": [issue.model_dump(mode="json") for issue in report.issues],
            }
        )

    if json_output:
        payload: Any = results[0] if len(results) == 1 and path.is_file() else {
            "count": len(results),
            "passed": all_passed,
            "strict": strict,
            "artifacts": results,
        }
        write_stdout_json(payload)
    else:
        render_inspection_reports(stderr_console, results)

    if not all_passed:
        raise typer.Exit(code=EXIT_RUNTIME_ERROR)


@app.command("import-corpus")
def import_corpus_command(
    corpus_dir: Annotated[
        Path,
        typer.Argument(help="Directory containing interactive_visual_im_*.html corpus files."),
    ],
    session_id: Annotated[
        str | None,
        typer.Option("--session-id", help="Optional explicit 16-hex session ID."),
    ] = None,
    root_id: Annotated[
        str | None,
        typer.Option("--root-id", help="Optional explicit 16-hex root node ID."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit imported session JSON to stdout."),
    ] = False,
) -> None:
    """Import an existing directory of interactive_visual_im_*.html files into a session DAG."""
    stderr_console = create_stderr_console()

    if not corpus_dir.is_dir():
        stderr_console.print(f"[red]Corpus directory not found: {corpus_dir}[/red]")
        raise typer.Exit(code=EXIT_USAGE_ERROR)

    if session_id is not None and not _SESSION_ID_RE.fullmatch(session_id):
        stderr_console.print(
            "[red]--session-id must be exactly 16 lowercase hexadecimal characters.[/red]"
        )
        raise typer.Exit(code=EXIT_USAGE_ERROR)

    store = SessionStore()
    engine = DrillDownEngine(MockBackend(), store)
    session = engine.import_corpus_session(
        corpus_dir,
        root_node_id=root_id,
        session_id=session_id,
    )
    doc_path = engine.last_document_path or store.document_path(session.session_id)

    render_session_tree(stderr_console, session)
    stderr_console.print(f"[bold]Compiled Visual Document:[/bold] {doc_path}")
    if json_output:
        payload = session.model_dump(mode="json")
        payload["document_path"] = str(doc_path)
        write_stdout_json(payload)
    else:
        write_stdout_line(session.session_id)


def _discover_directory_artifacts(directory: Path) -> list[tuple[Path, ParsedArtifact]]:
    canonical = sorted(
        p for p in directory.glob("interactive_visual_im_*.html") if p.is_file()
    )
    if canonical:
        return [(path, parse_artifact_file(path)) for path in canonical]

    discovered: list[tuple[Path, ParsedArtifact]] = []
    for path in sorted(directory.glob("*.html")):
        if not path.is_file() or path.name == "index.html":
            continue
        try:
            discovered.append((path, parse_artifact_file(path)))
        except ValueError:
            continue
    return discovered


@app.command("publish")
def publish_command(
    target: Annotated[
        str,
        typer.Argument(
            help=(
                "Directory of visual diagram part .html files (e.g. psychology/), "
                "a single diagram .html file, or a saved 16-hex session ID."
            ),
        ),
    ],
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            "-o",
            help=(
                "Output compiled HTML file (or directory -> index.html). "
                "Never overwrites interactive_visual_im_*.html diagram parts."
            ),
        ),
    ] = None,
    embed: Annotated[
        str,
        typer.Option(
            "--embed",
            help=(
                "Embedding mode: linked (relative iframe links) or srcdoc "
                "(self-contained single file)."
            ),
        ),
    ] = "linked",
    copy_diagrams: Annotated[
        bool | None,
        typer.Option(
            "--copy-diagrams/--no-copy-diagrams",
            help=(
                "In linked mode, copy visual diagram parts alongside --out for self-contained "
                "static hosting (defaults to True with --public-root, False otherwise)."
            ),
        ),
    ] = None,
    public_root: Annotated[
        Path | None,
        typer.Option(
            "--public-root",
            help=(
                f"Web server public root directory (default: {DEFAULT_PUBLIC_ROOT}/ via "
                "BOOM_PUBLIC_ROOT or --collection) where <public_root>/<collection>/index.html "
                "and <public_root>/index.html are built."
            ),
        ),
    ] = None,
    collection: Annotated[
        str | None,
        typer.Option(
            "--collection",
            help=(
                "Collection slug under --public-root "
                "(defaults to target dir name or session slug)."
            ),
        ),
    ] = None,
    title: Annotated[
        str | None,
        typer.Option("--title", help="Optional document title override."),
    ] = None,
    root_id: Annotated[
        str | None,
        typer.Option(
            "--root-id",
            help="Optional explicit root 16-hex node ID when publishing a directory.",
        ),
    ] = None,
    offline_html: Annotated[
        bool,
        typer.Option(
            "--offline-html/--no-offline-html",
            help="Omit external Google Fonts links in generated HTML documents.",
        ),
    ] = False,
    open_browser: Annotated[
        bool,
        typer.Option(
            "--open/--no-open",
            help="Open the compiled visual HTML document via detached xdg-open.",
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option(
            "--json",
            help="Emit machine-readable publish summary JSON to stdout.",
        ),
    ] = False,
) -> None:
    """Compile visual diagram parts or a saved session into a 4-section visual HTML document."""
    stderr_console = create_stderr_console()

    embed_clean = embed.strip().lower()
    if embed_clean not in {"linked", "srcdoc"}:
        stderr_console.print(
            f"[red]Invalid --embed value {embed!r}; expected 'linked' or 'srcdoc'.[/red]"
        )
        raise typer.Exit(code=EXIT_USAGE_ERROR)
    embed_mode: Literal["linked", "srcdoc"] = (
        "srcdoc" if embed_clean == "srcdoc" else "linked"
    )

    if root_id is not None and not _SESSION_ID_RE.fullmatch(root_id):
        stderr_console.print(
            "[red]--root-id must be exactly 16 lowercase hexadecimal characters.[/red]"
        )
        raise typer.Exit(code=EXIT_USAGE_ERROR)

    if out is not None and (public_root is not None or collection is not None):
        stderr_console.print(
            "[red]Specify either --out or --public-root/--collection, not both.[/red]"
        )
        raise typer.Exit(code=EXIT_USAGE_ERROR)

    try:
        validated_collection = (
            validate_collection_slug(collection) if collection is not None else None
        )
    except ValueError as exc:
        stderr_console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=EXIT_USAGE_ERROR) from exc

    effective_public_root = (
        resolve_public_root(
            public_root,
            collection=validated_collection,
            use_env_default=True,
        )
        if out is None
        else None
    )

    target_path = Path(target)
    try:
        is_file = target_path.is_file()
        is_dir = target_path.is_dir()
    except OSError:
        is_file = False
        is_dir = False

    session: ExplorationSession | None = None
    artifacts: list[ParsedArtifact] = []
    source_files: list[Path] = []
    default_out_path: Path
    default_slug: str

    if is_file:
        try:
            parsed_single = parse_artifact_file(target_path)
        except Exception as exc:
            stderr_console.print(
                f"[red]Failed to parse visual diagram part {target_path}: {exc}[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR) from exc
        if root_id is not None and root_id != parsed_single.node_id:
            stderr_console.print(
                f"[red]--root-id {root_id!r} does not match file node_id "
                f"{parsed_single.node_id!r}.[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR)
        artifacts = [parsed_single]
        source_files = [target_path.resolve()]
        default_out_path = target_path.parent / f"{target_path.stem}_document.html"
        default_slug = sanitize_collection_slug(target_path.stem, fallback=parsed_single.node_id)
    elif is_dir:
        try:
            discovered = _discover_directory_artifacts(target_path)
        except Exception as exc:
            stderr_console.print(
                f"[red]Failed to parse visual diagram parts in {target_path}: {exc}[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR) from exc
        if not discovered:
            stderr_console.print(
                f"[red]No visual diagram part .html files found in directory: {target_path}[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR)
        source_files = [p.resolve() for p, _ in discovered]
        artifacts = [art for _, art in discovered]
        if root_id is not None and root_id not in {art.node_id for art in artifacts}:
            stderr_console.print(
                f"[red]Requested --root-id {root_id!r} not found in {target_path}.[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR)
        default_out_path = target_path / "index.html"
        default_slug = sanitize_collection_slug(
            target_path.resolve().name,
            fallback="collection",
        )
    else:
        store = SessionStore()
        try:
            session = store.load(target)
        except Exception as exc:
            stderr_console.print(
                f"[red]Target '{target}' is not an existing file, directory, or session ID: "
                f"{exc}[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR) from exc
        if not session.nodes:
            stderr_console.print(
                f"[red]Session '{session.session_id}' contains no nodes to publish.[/red]"
            )
            raise typer.Exit(code=EXIT_RUNTIME_ERROR)
        if root_id is not None and root_id not in session.nodes:
            stderr_console.print(
                f"[red]Requested --root-id {root_id!r} not found in session "
                f"{session.session_id}.[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR)
        source_files = [
            Path(node.diagram_meta.artifact_path).resolve()
            for node in session.nodes.values()
        ]
        default_out_path = store.document_path(session.session_id)
        env = session.thematic_envelope
        slug_source = (
            (env.seed_word if env is not None and env.seed_word else None)
            or (env.domain if env is not None and env.domain else None)
            or session.session_id
        )
        default_slug = sanitize_collection_slug(slug_source, fallback=session.session_id)

    resolved_slug: str | None = None
    if effective_public_root is not None:
        resolved_slug = validated_collection or default_slug
        output_path = effective_public_root / resolved_slug / "index.html"
    elif out is not None:
        output_path = out if out.suffix.lower() in {".html", ".htm"} else (out / "index.html")
    else:
        output_path = default_out_path

    # Hard guard: NEVER overwrite or modify any interactive_visual_im_*.html or source diagram part!
    resolved_output = output_path.resolve()
    if FILENAME_RE.match(output_path.name) or resolved_output in {
        p.resolve() for p in source_files
    }:
        stderr_console.print(
            f"[red]Refusing to overwrite visual diagram part file: {output_path}. "
            "Choose a separate compiled document path (e.g. index.html).[/red]"
        )
        raise typer.Exit(code=EXIT_USAGE_ERROR)

    if copy_diagrams is None:
        should_copy = effective_public_root is not None and embed_mode == "linked"
    else:
        if copy_diagrams and embed_mode == "srcdoc":
            stderr_console.print(
                "[dim]Note: --copy-diagrams is skipped in srcdoc mode (diagrams are embedded "
                "inline).[/dim]"
            )
        should_copy = bool(copy_diagrams and embed_mode == "linked")

    output_dir = output_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    resolved_base_dir = output_dir.resolve()

    copied_paths: list[Path] = []
    effective_diagram_paths: list[Path] = []

    if session is not None:
        render_session = session
        if should_copy:
            updated_nodes: dict[str, ExplorationNode] = {}
            for nid, node in session.nodes.items():
                src = Path(node.diagram_meta.artifact_path)
                dst = output_dir / node.diagram_meta.filename
                if src.is_file() and src.resolve() != dst.resolve():
                    atomic_write_bytes(dst, src.read_bytes(), mode=0o644)
                    copied_paths.append(dst)
                    updated_meta = node.diagram_meta.model_copy(
                        update={"artifact_path": str(dst)}
                    )
                    updated_nodes[nid] = node.model_copy(update={"diagram_meta": updated_meta})
                else:
                    updated_nodes[nid] = node
            render_session = session.model_copy(update={"nodes": updated_nodes})

        entries = entries_from_session(
            render_session,
            base_dir=resolved_base_dir,
            load_raw_html=False,
        )
        for entry in entries:
            node_obj = render_session.nodes.get(entry.node_id)
            if node_obj is not None:
                effective_diagram_paths.append(Path(node_obj.diagram_meta.artifact_path))

        doc_html = render_session_document(
            render_session,
            base_dir=resolved_base_dir,
            embed_mode=embed_mode,
            title=title,
            offline_html=offline_html,
        )
        domain_hint = (
            render_session.thematic_envelope.domain
            if render_session.thematic_envelope is not None
            else None
        )
    else:
        render_artifacts: list[ParsedArtifact] = []
        for art in artifacts:
            src = Path(art.source_path) if art.source_path else None
            if should_copy and src is not None and src.is_file():
                dst = output_dir / art.filename
                if src.resolve() != dst.resolve():
                    atomic_write_bytes(dst, src.read_bytes(), mode=0o644)
                    copied_paths.append(dst)
                render_artifacts.append(art.model_copy(update={"source_path": str(dst)}))
            else:
                render_artifacts.append(art)

        entries = entries_from_artifacts(
            render_artifacts,
            base_dir=resolved_base_dir,
            root_node_id=root_id,
        )
        art_by_id = {art.node_id: art for art in render_artifacts}
        for entry in entries:
            matched_art = art_by_id.get(entry.node_id)
            if matched_art is not None and matched_art.source_path:
                effective_diagram_paths.append(Path(matched_art.source_path))

        doc_html = render_artifacts_document(
            render_artifacts,
            base_dir=resolved_base_dir,
            embed_mode=embed_mode,
            title=title,
            root_node_id=root_id,
            offline_html=offline_html,
        )
        domain_hint = entries[0].domain if entries else None

    written_path = atomic_write_text(output_path, doc_html, mode=0o644)

    public_index_path: Path | None = None
    if effective_public_root is not None and resolved_slug is not None:
        summary = build_collection_summary(
            slug=resolved_slug,
            entries=entries,
            title=title,
            domain=domain_hint,
        )
        public_index_path, _ = rebuild_public_root_index(
            effective_public_root,
            override_summaries={resolved_slug: summary},
            offline_html=offline_html,
        )

    if open_browser:
        launch = open_in_browser(
            written_path.resolve().as_uri(),
            no_open=False,
            print_url=False,
        )
        if not launch.opened:
            stderr_console.print(f"[dim]Auto-open skipped: {launch.reason}[/dim]")

    publish_payload: dict[str, Any] = {
        "output_path": str(written_path.resolve()),
        "embed_mode": embed_mode,
        "topic_count": len(entries),
        "topics": [
            {
                "node_id": entry.node_id,
                "parent_id": entry.parent_id,
                "depth": entry.depth,
                "topic": entry.topic,
                "prompt": entry.prompt,
                "diagram_filename": entry.diagram_filename,
                "diagram_href": entry.diagram_rel_href,
            }
            for entry in entries
        ],
        "diagram_files": [str(p.resolve()) for p in effective_diagram_paths],
    }
    if copied_paths:
        publish_payload["copied_diagrams"] = [str(p.resolve()) for p in copied_paths]
    if effective_public_root is not None and resolved_slug is not None:
        publish_payload["public_root"] = str(effective_public_root.resolve())
        publish_payload["collection"] = resolved_slug
        if public_index_path is not None:
            publish_payload["public_index_path"] = str(public_index_path.resolve())

    if json_output:
        write_stdout_json(publish_payload)
    else:
        render_publish_summary(stderr_console, publish_payload)
        write_stdout_line(str(written_path.resolve()))


@app.command("preview")
def preview_command(
    target: Annotated[
        str,
        typer.Argument(help="Path to an .html file, corpus directory, or saved 16-hex session ID."),
    ],
    port: Annotated[
        int,
        typer.Option("--port", min=0, max=65535, help="Loopback port (0 = ephemeral OS port)."),
    ] = 0,
    open_browser: Annotated[
        bool,
        typer.Option("--open/--no-open", help="Open the preview URL via detached xdg-open."),
    ] = True,
    token: Annotated[
        bool,
        typer.Option(
            "--token/--no-token",
            help="Require a per-launch random URL token checked with hmac.compare_digest.",
        ),
    ] = False,
    node: Annotated[
        str | None,
        typer.Option("--node", help="Specific 16-hex node ID to open first."),
    ] = None,
) -> None:
    """Serve an HTML artifact, corpus dir, or session on a hardened loopback preview server."""
    stderr_console = create_stderr_console()
    server = PreviewServer(port=port, require_token=token)
    initial_node_id: str | None = node

    target_path = Path(target)
    try:
        is_file = target_path.is_file()
        is_dir = target_path.is_dir()
    except OSError:
        is_file = False
        is_dir = False

    if is_file:
        entry = server.register_file(target_path)
        initial_node_id = initial_node_id or entry.node_id
    elif is_dir:
        entries = server.register_directory(target_path)
        if not entries:
            stderr_console.print(f"[red]No .html files found in {target_path}[/red]")
            raise typer.Exit(code=EXIT_USAGE_ERROR)
        if initial_node_id is None and len(entries) == 1:
            initial_node_id = entries[0].node_id
    else:
        store = SessionStore()
        try:
            session = store.load(target)
        except Exception as exc:
            stderr_console.print(
                f"[red]Target '{target}' is not an existing file, directory, or session ID: "
                f"{exc}[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR) from exc
        server.register_session(session)
        initial_node_id = initial_node_id or session.cursor_node_id or session.root_node_id

    server.start()
    try:
        url = server.url_for(initial_node_id)
        launch = open_in_browser(url, no_open=not open_browser, print_url=True)
        if not launch.opened:
            stderr_console.print(f"[dim]Auto-open skipped: {launch.reason}[/dim]")
        stderr_console.print(
            f"[dim]Serving {len(server.entries)} diagram(s) on 127.0.0.1:{server.port}. "
            "Press Ctrl+C to stop.[/dim]"
        )
        server.serve_forever()
    except KeyboardInterrupt:
        stderr_console.print("[dim]Preview server stopped.[/dim]")
    finally:
        server.stop()


@sessions_app.callback(invoke_without_command=True)
def sessions_default(
    ctx: typer.Context,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit sessions list as JSON to stdout."),
    ] = False,
) -> None:
    """List saved sessions when invoked without a subcommand."""
    if ctx.invoked_subcommand is None:
        sessions_list_command(json_output=json_output)


@sessions_app.command("list")
def sessions_list_command(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit sessions list as JSON to stdout."),
    ] = False,
) -> None:
    """List all saved exploration sessions in XDG state storage."""
    stderr_console = create_stderr_console()
    store = SessionStore()
    summaries = _collect_session_summaries(store)
    if json_output:
        write_stdout_json(summaries)
    else:
        render_session_list(stderr_console, summaries)


@sessions_app.command("tree")
def sessions_tree_command(
    session_id: Annotated[str, typer.Argument(help="16-hex session ID.")],
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit session graph JSON to stdout."),
    ] = False,
) -> None:
    """Render the DAG tree of a saved exploration session."""
    stderr_console = create_stderr_console()
    store = SessionStore()
    try:
        session = store.load(session_id)
    except Exception as exc:
        stderr_console.print(f"[red]Could not load session '{session_id}': {exc}[/red]")
        raise typer.Exit(code=EXIT_RUNTIME_ERROR) from exc

    if json_output:
        write_stdout_json(
            {
                "session_id": session.session_id,
                "root_node_id": session.root_node_id,
                "cursor_node_id": session.cursor_node_id,
                "nodes": {
                    nid: {
                        "node_id": n.node_id,
                        "parent_id": n.parent_id,
                        "depth": n.depth,
                        "title": n.diagram_meta.title,
                        "prompt": n.canonical_prompt,
                    }
                    for nid, n in session.nodes.items()
                },
                "edges": [edge.model_dump(mode="json") for edge in session.edges],
            }
        )
    else:
        render_session_tree(stderr_console, session)


@sessions_app.command("show")
def sessions_show_command(
    session_id: Annotated[str, typer.Argument(help="16-hex session ID.")],
    node: Annotated[
        str | None,
        typer.Option("--node", help="Optional specific node ID (or prefix) to display."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit full session or node JSON to stdout."),
    ] = False,
) -> None:
    """Show detailed metadata for a saved session or one of its nodes."""
    stderr_console = create_stderr_console()
    store = SessionStore()
    try:
        session = store.load(session_id)
    except Exception as exc:
        stderr_console.print(f"[red]Could not load session '{session_id}': {exc}[/red]")
        raise typer.Exit(code=EXIT_RUNTIME_ERROR) from exc

    if node is not None:
        resolved = _resolve_node_prefix(session, node)
        if resolved is None:
            stderr_console.print(
                f"[red]Node '{node}' not found in session {session_id}.[/red]"
            )
            raise typer.Exit(code=EXIT_USAGE_ERROR)
        target_node = session.nodes[resolved]
        if json_output:
            write_stdout_json(target_node.model_dump(mode="json"))
        else:
            render_node_presentation(stderr_console, target_node)
        return

    if json_output:
        write_stdout_json(session.model_dump(mode="json"))
    else:
        render_session_tree(stderr_console, session)
        if session.cursor_node_id and session.cursor_node_id in session.nodes:
            render_node_presentation(stderr_console, session.nodes[session.cursor_node_id])


@sessions_app.command("delete")
def sessions_delete_command(
    session_id: Annotated[str, typer.Argument(help="16-hex session ID to delete.")],
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit deletion result JSON to stdout."),
    ] = False,
) -> None:
    """Delete a saved exploration session from XDG state storage."""
    stderr_console = create_stderr_console()
    store = SessionStore()
    try:
        store.delete(session_id)
    except Exception as exc:
        stderr_console.print(f"[red]Could not delete session '{session_id}': {exc}[/red]")
        raise typer.Exit(code=EXIT_RUNTIME_ERROR) from exc

    if json_output:
        write_stdout_json({"deleted": True, "session_id": session_id})
    else:
        stderr_console.print(f"[green]Deleted session {session_id}.[/green]")


async def _collect_doctor_report() -> dict[str, Any]:
    creds = resolve_gemini_credentials()
    corpus = _default_corpus_dir()
    base_config = BackendConfig(corpus_dir=corpus)

    genai_ver = _package_version("google-genai")
    ag_sdk_ver = _package_version("google-antigravity")

    backends_info: dict[str, dict[str, Any]] = {}

    async def _probe_backend(
        name: str,
        factory: Any,
    ) -> dict[str, Any]:
        instance: NeonBackend | None = None
        try:
            instance = factory()
            health = await instance.check_health()
            data = health.model_dump(mode="json")
            summary_parts = [
                p
                for p in (
                    str(data.get("auth_status") or "").strip(),
                    str(data.get("error") or "").strip(),
                )
                if p
            ]
            data["detail"] = " | ".join(summary_parts)
            return data
        except Exception as exc:
            return {
                "backend": name,
                "available": False,
                "error": scrub_secrets(str(exc)),
                "detail": scrub_secrets(str(exc)),
            }
        finally:
            if instance is not None:
                with contextlib.suppress(Exception):
                    await instance.aclose()

    agy_info = await _probe_backend("agy", lambda: AgyCliBackend(base_config))
    agy_info.setdefault("model", "gemini-4-neon-xhigh")
    backends_info["agy"] = agy_info

    genai_info = await _probe_backend("genai", lambda: GenAIBackend(base_config))
    genai_info["version"] = genai_ver
    genai_info.setdefault("model", "gemini-4-neon")
    if genai_ver and _version_tuple(genai_ver) < (3, 12, 0):
        note = (
            f"google-genai {genai_ver} detected: XHIGH works cleanly via Interactions API "
            "(upgrade to >=3.12.0 for native types.ThinkingLevel.XHIGH)"
        )
        existing_detail = str(genai_info.get("detail") or "").strip()
        genai_info["detail"] = f"{existing_detail}; {note}" if existing_detail else note
        genai_info["upgrade_hint"] = "pip install -U 'google-genai>=3.12.0'"
    backends_info["genai"] = genai_info

    ag_sdk_info = await _probe_backend(
        "antigravity-sdk", lambda: AntigravitySdkBackend(base_config)
    )
    ag_sdk_info["version"] = ag_sdk_ver
    if ag_sdk_ver and _version_tuple(ag_sdk_ver) < (0, 1, 24):
        guard_note = (
            f"google-antigravity {ag_sdk_ver} blocked by >=0.1.24 version guard "
            "(0.1.22 sends 'extra_high' instead of 'xhigh')"
        )
        ag_sdk_info["available"] = False
        ag_sdk_info["version_guard_blocked"] = True
        ag_sdk_info["detail"] = guard_note
    backends_info["antigravity-sdk"] = ag_sdk_info

    replay_info = await _probe_backend("replay", lambda: ReplayBackend(base_config))
    replay_info["corpus_dir"] = str(corpus) if corpus else None
    backends_info["replay"] = replay_info

    mock_info = await _probe_backend("mock", lambda: MockBackend(base_config))
    backends_info["mock"] = mock_info

    recommended = "replay"
    for candidate_name in ("agy", "genai", "antigravity-sdk", "replay"):
        if backends_info.get(candidate_name, {}).get("available"):
            recommended = candidate_name
            break

    can_open, browser_reason, launcher = can_open_browser()

    xdg_paths = {
        "config_dir": str(config_dir()),
        "data_dir": str(data_dir()),
        "state_dir": str(state_dir()),
        "cache_dir": str(cache_dir()),
        "runtime_dir": str(runtime_dir()),
    }

    return {
        "runtime": {
            "python_version": platform.python_version(),
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "is_linux": sys.platform.startswith("linux"),
        },
        "recommended_backend": recommended,
        "backends": backends_info,
        "credentials": {
            "source": creds.source,
            "has_api_key": creds.api_key is not None,
            "use_vertexai": creds.use_vertexai,
            "project": creds.project,
            "location": creds.location,
        },
        "xdg": xdg_paths,
        "desktop": {
            "xdg_open": detect_browser_launcher(),
            "launcher": launcher,
            "display": os.environ.get("DISPLAY"),
            "wayland_display": os.environ.get("WAYLAND_DISPLAY"),
            "ssh_session": bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY")),
            "ci": bool(os.environ.get("CI")),
            "can_open": can_open,
            "reason": browser_reason,
        },
    }


@app.command("doctor")
def doctor_command(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit Linux runtime & backend diagnostics as JSON to stdout."),
    ] = False,
) -> None:
    """Verify Linux environment, Gemini 4 Neon (XHIGH) backends, XDG paths, and xdg-open."""
    stderr_console = create_stderr_console()
    report = asyncio.run(_collect_doctor_report())
    if json_output:
        write_stdout_json(report)
    else:
        render_doctor_report(stderr_console, report)


def main() -> None:
    """Main POSIX console entry point for `boom` and `boom-drill`."""
    stderr_console = create_stderr_console()
    with InterruptController(stderr_console=stderr_console):
        try:
            result = app(standalone_mode=False)
        except BrokenPipeError:
            handle_broken_pipe()
            sys.exit(EXIT_OK)
        except KeyboardInterrupt:
            sys.exit(EXIT_SIGINT)
        except SigTermInterrupt:
            sys.exit(EXIT_SIGTERM)
        except typer.Exit as exc:
            sys.exit(exc.exit_code)
        except click.exceptions.Exit as exc:
            sys.exit(exc.exit_code)
        except click.exceptions.UsageError as exc:
            stderr_console.print(f"[red]Usage error:[/red] {exc.format_message()}")
            sys.exit(EXIT_USAGE_ERROR)
        except click.exceptions.Abort:
            sys.exit(EXIT_SIGINT)
        except BoomDrillError as exc:
            stderr_console.print(f"[red]Error:[/red] {scrub_secrets(str(exc))}")
            sys.exit(EXIT_RUNTIME_ERROR)
        except Exception as exc:
            stderr_console.print(f"[red]Unexpected error:[/red] {scrub_secrets(str(exc))}")
            sys.exit(EXIT_RUNTIME_ERROR)

        if isinstance(result, int) and not isinstance(result, bool) and result != EXIT_OK:
            sys.exit(result)


if __name__ == "__main__":
    main()
