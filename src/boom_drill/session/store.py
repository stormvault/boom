"""Atomic, flock-guarded XDG persistence store for ExplorationSession and HTML artifacts."""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from boom_drill.corpus.parser import (
    NODE_ID_RE,
    artifact_filename,
    extract_dom_summary,
    parse_artifact_file,
)
from boom_drill.html.document import (
    CollectionSummary,
    TopicEntry,
    entries_from_artifacts,
    render_public_root_index,
    render_session_document,
)
from boom_drill.linux.fs import atomic_write_text, file_lock
from boom_drill.linux.xdg import data_dir as default_data_dir
from boom_drill.linux.xdg import state_dir as default_state_dir
from boom_drill.models.domain import ExplorationSession, SessionState

DEFAULT_PUBLIC_ROOT = Path("public")
_COLLECTION_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class SessionIndexEntry(BaseModel):
    """Lightweight session summary stored in `$XDG_STATE_HOME/boom-drill/index.json`."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    domain: str | None = None
    core_phenomenon: str | None = None
    root_node_id: str | None = None
    cursor_node_id: str | None = None
    node_count: int = Field(ge=0)
    state: SessionState
    created_at: datetime
    updated_at: datetime


class _SessionIndexFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    sessions: dict[str, SessionIndexEntry] = Field(default_factory=dict)


def _validate_hex_id(value: str, label: str) -> str:
    if not NODE_ID_RE.fullmatch(value):
        raise ValueError(f"Invalid 16-hex {label}: {value!r}")
    return value


def validate_collection_slug(slug: str) -> str:
    """Validate a safe URL/directory slug for collections under the public web root."""
    cleaned = slug.strip()
    if not _COLLECTION_SLUG_RE.fullmatch(cleaned):
        raise ValueError(
            f"Invalid collection slug {slug!r}: use 1-64 lowercase letters, digits, "
            "hyphens, or underscores (must start with a letter or digit)."
        )
    return cleaned


def sanitize_collection_slug(raw: str, *, fallback: str = "collection") -> str:
    """Convert an arbitrary name, seed word, or domain string into a safe collection slug."""
    lowered = raw.strip().lower()
    collapsed = re.sub(r"[^a-z0-9_-]+", "-", lowered)
    trimmed = collapsed.strip("-_")[:64].rstrip("-_")
    if trimmed and _COLLECTION_SLUG_RE.fullmatch(trimmed):
        return trimmed
    fb = re.sub(r"[^a-z0-9_-]+", "-", fallback.strip().lower()).strip("-_")[:64]
    if fb and _COLLECTION_SLUG_RE.fullmatch(fb):
        return fb
    return "collection"


def resolve_public_root(
    public_root: Path | None = None,
    *,
    collection: str | None = None,
    env: Mapping[str, str] | None = None,
    use_env_default: bool = True,
) -> Path | None:
    """Resolve the active web server public root directory, or None if not requested."""
    if public_root is not None:
        return Path(public_root).expanduser()
    active_env = env if env is not None else os.environ
    env_root = active_env.get("BOOM_PUBLIC_ROOT", "").strip()
    if use_env_default and env_root:
        return Path(env_root).expanduser()
    if collection is not None:
        if env_root:
            return Path(env_root).expanduser()
        return DEFAULT_PUBLIC_ROOT
    return None


def build_collection_summary(
    slug: str,
    entries: Sequence[TopicEntry],
    *,
    title: str | None = None,
    domain: str | None = None,
) -> CollectionSummary:
    """Construct a `CollectionSummary` for `public/index.html` from compiled `TopicEntry` items."""
    safe_slug = validate_collection_slug(slug)
    human_slug = safe_slug.replace("-", " ").replace("_", " ").title()
    resolved_domain = (
        domain
        or (entries[0].domain if entries and entries[0].domain else "")
        or human_slug
    )
    resolved_title = (title or "").strip() or resolved_domain or human_slug
    return CollectionSummary(
        slug=safe_slug,
        title=resolved_title,
        domain=resolved_domain,
        href=f"{safe_slug}/index.html",
        topics=[entry.topic for entry in entries],
        prompt_count=len(entries),
        diagram_count=len(entries),
        root_prompt=entries[0].prompt if entries else "",
    )


def scan_public_collections(
    public_root: Path,
    *,
    override_summaries: Mapping[str, CollectionSummary] | None = None,
) -> list[CollectionSummary]:
    """Scan published collection subdirs under `public_root` into `CollectionSummary` rows."""
    root = Path(public_root)
    overrides = dict(override_summaries or {})
    collections: list[CollectionSummary] = []

    if not root.is_dir():
        return collections

    for subdir in sorted(root.iterdir(), key=lambda p: p.name):
        if not subdir.is_dir() or subdir.name.startswith("."):
            continue
        slug = subdir.name
        if not _COLLECTION_SLUG_RE.fullmatch(slug):
            continue
        if slug in overrides:
            collections.append(overrides[slug])
            continue

        diagram_files = sorted(
            p for p in subdir.glob("interactive_visual_im_*.html") if p.is_file()
        )
        index_file = subdir / "index.html"
        if diagram_files:
            parsed = []
            for file_path in diagram_files:
                try:
                    parsed.append(parse_artifact_file(file_path))
                except Exception:
                    continue
            if parsed:
                entries = entries_from_artifacts(parsed, base_dir=subdir.resolve())
                existing_title: str | None = None
                if index_file.is_file():
                    try:
                        dom = extract_dom_summary(index_file.read_text(encoding="utf-8"))
                        if dom.title:
                            existing_title = dom.title
                    except Exception:
                        existing_title = None
                collections.append(
                    build_collection_summary(slug, entries, title=existing_title)
                )
                continue

        if index_file.is_file():
            fallback_title = slug.replace("-", " ").replace("_", " ").title()
            try:
                dom = extract_dom_summary(index_file.read_text(encoding="utf-8"))
                if dom.title:
                    fallback_title = dom.title
            except Exception:
                pass
            collections.append(
                CollectionSummary(
                    slug=slug,
                    title=fallback_title,
                    domain=fallback_title,
                    href=f"{slug}/index.html",
                    topics=[],
                    prompt_count=0,
                    diagram_count=0,
                    root_prompt="",
                )
            )

    return collections


def rebuild_public_root_index(
    public_root: Path,
    *,
    override_summaries: Mapping[str, CollectionSummary] | None = None,
    site_title: str = "HTML Boom — Visual Explorations",
    base_url: str | None = None,
    offline_html: bool = False,
) -> tuple[Path, list[CollectionSummary]]:
    """Scan collections under `public_root` and atomically write `<public_root>/index.html`."""
    root = Path(public_root)
    root.mkdir(parents=True, exist_ok=True)
    collections = scan_public_collections(root, override_summaries=override_summaries)
    html_text = render_public_root_index(
        collections,
        site_title=site_title,
        base_url=base_url,
        offline_html=offline_html,
    )
    index_path = atomic_write_text(root / "index.html", html_text, mode=0o644)
    return index_path, collections


def _entry_from_session(session: ExplorationSession) -> SessionIndexEntry:
    env = session.thematic_envelope
    return SessionIndexEntry(
        session_id=session.session_id,
        domain=env.domain if env is not None else None,
        core_phenomenon=env.core_phenomenon if env is not None else None,
        root_node_id=session.root_node_id,
        cursor_node_id=session.cursor_node_id,
        node_count=len(session.nodes),
        state=session.state,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


class SessionStore:
    """Persistence manager for exploration session JSON files, index, and HTML artifacts."""

    def __init__(
        self,
        state_dir: Path | None = None,
        data_dir: Path | None = None,
    ) -> None:
        self.state_dir = Path(state_dir) if state_dir is not None else default_state_dir()
        self.data_dir = Path(data_dir) if data_dir is not None else default_data_dir()
        self.sessions_dir = self.state_dir / "sessions"
        self.index_path = self.state_dir / "index.json"
        self.lock_path = self.state_dir / "sessions.lock"

    def _session_path(self, session_id: str) -> Path:
        _validate_hex_id(session_id, "session_id")
        return self.sessions_dir / f"{session_id}.json"

    def artifact_dir(self, session_id: str) -> Path:
        """Return default artifact storage directory for `session_id`."""
        _validate_hex_id(session_id, "session_id")
        return self.data_dir / "sessions" / session_id / "artifacts"

    def _ensure_private_dirs(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.sessions_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.sessions_dir, 0o700)

    def _load_or_rebuild_index_unlocked(self) -> _SessionIndexFile:
        if self.index_path.exists():
            try:
                return _SessionIndexFile.model_validate_json(
                    self.index_path.read_text(encoding="utf-8")
                )
            except Exception:
                pass

        rebuilt = _SessionIndexFile()
        if self.sessions_dir.exists():
            for path in sorted(self.sessions_dir.glob("*.json")):
                try:
                    session = ExplorationSession.model_validate_json(
                        path.read_text(encoding="utf-8")
                    )
                except Exception:
                    continue
                rebuilt.sessions[session.session_id] = _entry_from_session(session)
        return rebuilt

    def _write_index_unlocked(self, index: _SessionIndexFile) -> None:
        payload = json.dumps(index.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
        atomic_write_text(self.index_path, payload, mode=0o600)

    def save(self, session: ExplorationSession) -> Path:
        """Atomically persist `session` and update `index.json` under `sessions.lock`."""
        session_path = self._session_path(session.session_id)
        with file_lock(self.lock_path):
            self._ensure_private_dirs()
            atomic_write_text(
                session_path,
                session.model_dump_json(indent=2) + "\n",
                mode=0o600,
            )
            index = self._load_or_rebuild_index_unlocked()
            index.sessions[session.session_id] = _entry_from_session(session)
            self._write_index_unlocked(index)
        return session_path

    def load(self, session_id: str) -> ExplorationSession:
        """Load and validate an `ExplorationSession` by its 16-hex `session_id`."""
        session_path = self._session_path(session_id)
        if not session_path.exists():
            raise FileNotFoundError(f"Session {session_id!r} not found at {session_path}")
        return ExplorationSession.model_validate_json(session_path.read_text(encoding="utf-8"))

    def list_sessions(self) -> list[SessionIndexEntry]:
        """Return indexed sessions ordered newest `updated_at` first."""
        if not self.sessions_dir.exists() and not self.index_path.exists():
            return []
        with file_lock(self.lock_path):
            index = self._load_or_rebuild_index_unlocked()
            entries = list(index.sessions.values())
        entries.sort(key=lambda item: (item.updated_at, item.session_id), reverse=True)
        return entries

    def delete(self, session_id: str, *, delete_artifacts: bool = False) -> bool:
        """Delete a stored session (and optionally its artifacts); returns True if existed."""
        session_path = self._session_path(session_id)
        existed = False
        with file_lock(self.lock_path):
            if session_path.exists():
                session_path.unlink()
                existed = True
            if self.index_path.exists():
                index = self._load_or_rebuild_index_unlocked()
                if session_id in index.sessions:
                    del index.sessions[session_id]
                    existed = True
                self._write_index_unlocked(index)
        if delete_artifacts:
            art_root = self.data_dir / "sessions" / session_id
            if art_root.exists():
                shutil.rmtree(art_root)
        return existed

    def document_path(
        self,
        session_id: str,
        *,
        out_dir: Path | None = None,
        filename: str = "index.html",
    ) -> Path:
        """Return the compiled visual HTML document path for `session_id`."""
        _validate_hex_id(session_id, "session_id")
        if Path(filename).name != filename or filename in {"", ".", ".."}:
            raise ValueError(f"Invalid document filename: {filename!r}")
        target_dir = Path(out_dir) if out_dir is not None else self.artifact_dir(session_id)
        return target_dir / filename

    def write_artifact_html(
        self,
        session_id: str,
        node_id: str,
        html_text: str,
        out_dir: Path | None = None,
    ) -> Path:
        """Atomically write an interactive HTML artifact with canonical filename."""
        _validate_hex_id(session_id, "session_id")
        filename = artifact_filename(node_id)
        target_dir = Path(out_dir) if out_dir is not None else self.artifact_dir(session_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / filename
        return atomic_write_text(target_path, html_text, mode=0o644)

    def write_session_document(
        self,
        session: ExplorationSession,
        *,
        out_dir: Path | None = None,
        embed_mode: Literal["linked", "srcdoc"] = "linked",
        filename: str = "index.html",
        title: str | None = None,
        offline_html: bool = False,
    ) -> Path:
        """Compile and atomically write the 4-section visual HTML document for `session`."""
        target_path = self.document_path(
            session.session_id,
            out_dir=out_dir,
            filename=filename,
        )
        target_dir = target_path.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        html_text = render_session_document(
            session,
            base_dir=target_dir.resolve(),
            embed_mode=embed_mode,
            title=title,
            offline_html=offline_html,
        )
        return atomic_write_text(target_path, html_text, mode=0o644)


__all__ = [
    "DEFAULT_PUBLIC_ROOT",
    "SessionIndexEntry",
    "SessionStore",
    "build_collection_summary",
    "rebuild_public_root_index",
    "resolve_public_root",
    "sanitize_collection_slug",
    "scan_public_collections",
    "validate_collection_slug",
]
