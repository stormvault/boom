"""Hardened loopback-only HTTP preview server with sandwiched Markdown + iframe shell."""

from __future__ import annotations

import hmac
import html
import json
import re
import secrets
import threading
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from markdown_it import MarkdownIt

from boom_drill.corpus.parser import parse_artifact_file
from boom_drill.models.domain import (
    ArtifactFlavor,
    DiagramTopology,
    ExplorationSession,
    FollowUpSuggestion,
    RelationDecisionKind,
)

_SAFE_NODE_ID_RE = re.compile(r"^[0-9a-f]{16}$")
_HR_LINE_RE = re.compile(r"^[ \t]*-{3,}[ \t]*$")
_FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")

_MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table")

_SHELL_CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "frame-src 'self'; "
    "img-src data:; "
    "base-uri 'none'; "
    "form-action 'none'"
)


@dataclass
class PreviewEntry:
    """Single previewable interactive diagram artifact registered in the preview server."""

    node_id: str
    title: str
    prompt: str
    answer_markdown: str
    flavor: ArtifactFlavor
    topology: DiagramTopology
    html_path: Path
    parent_id: str | None = None
    child_ids: list[str] = field(default_factory=list)
    depth: int = 0
    bridge_statement: str | None = None
    followups: list[FollowUpSuggestion] = field(default_factory=list)


def split_answer_at_widget_slot(answer_markdown: str) -> tuple[str, str, str]:
    """Split Answer Markdown cleanly into (before_prose, intro_bridge, guided_callout).

    Recognizes standalone ``---`` horizontal rules outside fenced code blocks while
    preserving Markdown table separator rows (``| --- | --- |``) untouched:

    - Two or more ``---`` lines (canonical ``portable_v1`` and Follow-Up A/B): splits at
      the last two ``---`` dividers so the diagram sits between intro bridge and callout.
    - One ``---`` line (Root ``aaf30a58e9e55b7c``): splits main prose at ``---``, then
      separates the first trailing paragraph (intro bridge) from remaining paragraphs
      (guided callout) so the diagram renders cleanly in sandwich layout.
    - Zero ``---`` lines: keeps full prose before the diagram.
    """
    lines = answer_markdown.splitlines()
    hr_indices: list[int] = []
    in_fence = False
    fence_marker = ""

    for idx, line in enumerate(lines):
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker:
                in_fence = False
                fence_marker = ""
            continue
        if not in_fence and _HR_LINE_RE.match(line):
            hr_indices.append(idx)

    if len(hr_indices) >= 2:
        first_hr = hr_indices[-2]
        second_hr = hr_indices[-1]
        before = "\n".join(lines[:first_hr]).strip()
        intro = "\n".join(lines[first_hr + 1 : second_hr]).strip()
        after = "\n".join(lines[second_hr + 1 :]).strip()
        return before, intro, after

    if len(hr_indices) == 1:
        hr_idx = hr_indices[0]
        before = "\n".join(lines[:hr_idx]).strip()
        tail = "\n".join(lines[hr_idx + 1 :]).strip()
        paragraphs = [p.strip() for p in re.split(r"\n[ \t]*\n+", tail) if p.strip()]
        if len(paragraphs) >= 2:
            return before, paragraphs[0], "\n\n".join(paragraphs[1:])
        return before, tail, ""

    return answer_markdown.strip(), "", ""


def _render_markdown(text: str) -> str:
    if not text.strip():
        return ""
    return _MARKDOWN.render(text)


def _token_query(token: str | None) -> str:
    return f"?token={token}" if token else ""


def _build_nav_links(
    entry: PreviewEntry,
    entries: dict[str, PreviewEntry],
    token_qs: str,
) -> str:
    links: list[str] = [f'<a class="nav-pill" href="/{token_qs}">All Diagrams ({len(entries)})</a>']

    if entry.parent_id and entry.parent_id in entries:
        parent = entries[entry.parent_id]
        label = html.escape(parent.title)
        links.append(
            f'<a class="nav-pill" href="/view/{parent.node_id}{token_qs}">'
            f"&larr; Parent: {label}</a>"
        )

    for child_id in entry.child_ids:
        child = entries.get(child_id)
        if child is not None:
            label = html.escape(child.title)
            links.append(
                f'<a class="nav-pill nav-pill--child" href="/view/{child.node_id}{token_qs}">'
                f"Drill-Down: {label} &rarr;</a>"
            )

    if not entry.parent_id and not entry.child_ids and len(entries) > 1:
        for other_id, other in entries.items():
            if other_id == entry.node_id:
                continue
            label = html.escape(other.title)
            links.append(
                f'<a class="nav-pill" href="/view/{other.node_id}{token_qs}">{label}</a>'
            )

    return "\n".join(links)


def render_reader_shell(
    entry: PreviewEntry,
    entries: dict[str, PreviewEntry],
    *,
    token: str | None = None,
) -> str:
    """Render the sandwiched HTML reader shell hosting `/raw/<node_id>` in an iframe."""
    token_qs = _token_query(token)
    before_md, intro_md, after_md = split_answer_at_widget_slot(entry.answer_markdown)

    before_html = _render_markdown(before_md)
    intro_html = _render_markdown(intro_md)
    after_html = _render_markdown(after_md)
    nav_html = _build_nav_links(entry, entries, token_qs)

    bridge_html = ""
    if entry.bridge_statement:
        bridge_html = (
            '<div class="bridge-badge" role="note">'
            '<span class="bridge-tag">CAUSAL BRIDGE</span>'
            f"<p>{html.escape(entry.bridge_statement)}</p>"
            "</div>"
        )

    intro_section = (
        f'<section class="diagram-intro">{intro_html}</section>' if intro_html else ""
    )
    after_section = (
        f'<section class="guided-callout">{after_html}</section>' if after_html else ""
    )

    followups_html = ""
    if entry.followups:
        items: list[str] = []
        for idx, fu in enumerate(entry.followups, start=1):
            items.append(
                "<li>"
                f'<span class="fu-op">[{idx}] {html.escape(fu.operator.value)}</span> '
                f"<strong>{html.escape(fu.title)}</strong>"
                f"<p>{html.escape(fu.prompt)}</p>"
                "</li>"
            )
        followups_html = (
            '<section class="followups-card">'
            "<h3>Suggested Drill-Downs</h3>"
            f'<ol class="followups-list">{"".join(items)}</ol>'
            "</section>"
        )

    safe_title = html.escape(entry.title)
    safe_prompt = html.escape(entry.prompt)
    raw_url = f"/raw/{entry.node_id}{token_qs}"
    node_id_json = json.dumps(entry.node_id)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_title} — boom-drill preview</title>
<style>
:root {{
  --surface: #fdfcfc;
  --surface-dim: #f2f0f0;
  --surface-bright: #ffffff;
  --on-surface: #000000;
  --on-surface-variant: rgba(0, 0, 0, 0.65);
  --primary: #3186ff;
  --accent-container: #dcf1ff;
  --stroke-default: #e3e3e3;
  --ff-sans: system-ui, -apple-system, 'Inter', 'Noto Sans', sans-serif;
  --ff-mono: 'JetBrains Mono', 'Noto Sans Mono', ui-monospace, monospace;
  color-scheme: light;
}}
:root[data-theme="dark"] {{
  --surface: #0f0f0f;
  --surface-dim: #141414;
  --surface-bright: #1c1c1c;
  --on-surface: #e0e0e0;
  --on-surface-variant: rgba(255, 255, 255, 0.64);
  --primary: #9dd2ff;
  --accent-container: #192967;
  --stroke-default: #2d2f38;
  color-scheme: dark;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  padding: 0 16px 56px;
  background: var(--surface);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  line-height: 1.65;
}}
.reader-shell {{
  max-width: 780px;
  margin: 0 auto;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 16px 0;
  border-bottom: 1px solid var(--stroke-default);
}}
.brand {{
  font-family: var(--ff-mono);
  font-size: 13px;
  color: var(--on-surface-variant);
}}
.brand strong {{ color: var(--on-surface); }}
.topbar-actions {{
  display: flex;
  align-items: center;
  gap: 8px;
}}
.btn {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--stroke-default);
  background: var(--surface-bright);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  font-size: 13px;
  text-decoration: none;
  cursor: pointer;
}}
.btn:hover {{ border-color: var(--primary); }}
.dag-nav {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 14px 0 4px;
}}
.nav-pill {{
  display: inline-block;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--stroke-default);
  background: var(--surface-dim);
  color: var(--on-surface);
  font-size: 13px;
  text-decoration: none;
}}
.nav-pill--child {{
  background: var(--accent-container);
  border-color: var(--primary);
}}
.prompt-card {{
  margin: 18px 0 16px;
  padding: 18px 22px;
  border-radius: 20px;
  background: var(--surface-dim);
  border: 1px solid var(--stroke-default);
}}
.prompt-label {{
  font-family: var(--ff-mono);
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--primary);
  margin-bottom: 6px;
}}
.prompt-text {{
  margin: 0;
  font-size: 19px;
  font-weight: 550;
  line-height: 1.4;
}}
.bridge-badge {{
  margin: 0 0 20px;
  padding: 14px 18px;
  border-radius: 16px;
  background: var(--accent-container);
  border: 1px solid var(--primary);
}}
.bridge-tag {{
  display: inline-block;
  font-family: var(--ff-mono);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--primary);
  margin-bottom: 4px;
}}
.bridge-badge p {{ margin: 4px 0 0; font-size: 14px; }}
.answer-prose h2 {{
  margin-top: 28px;
  font-size: 21px;
  line-height: 1.3;
}}
.answer-prose h3 {{
  margin-top: 22px;
  font-size: 17px;
  line-height: 1.35;
}}
.answer-prose table {{
  width: 100%;
  border-collapse: collapse;
  margin: 18px 0;
  font-size: 14px;
}}
.answer-prose th, .answer-prose td {{
  border: 1px solid var(--stroke-default);
  padding: 8px 10px;
  text-align: left;
  vertical-align: top;
}}
.answer-prose th {{ background: var(--surface-dim); }}
.diagram-intro {{
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid var(--stroke-default);
  color: var(--on-surface-variant);
}}
.diagram-stage {{
  margin: 18px 0;
  padding: 16px;
  border-radius: 28px;
  background: var(--surface);
  border: 1px solid var(--stroke-default);
}}
#diagram-frame {{
  width: 100%;
  max-width: 720px;
  min-height: 520px;
  display: block;
  margin: 0 auto;
  border: 0;
  background: transparent;
}}
.guided-callout {{
  margin-top: 18px;
  padding: 16px 20px;
  border-radius: 18px;
  background: var(--surface-dim);
  border-left: 3px solid var(--primary);
}}
.guided-callout p:first-child {{ margin-top: 0; }}
.guided-callout p:last-child {{ margin-bottom: 0; }}
.followups-card {{
  margin-top: 28px;
  padding: 18px 22px;
  border-radius: 20px;
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
}}
.followups-card h3 {{ margin-top: 0; font-size: 16px; }}
.followups-list {{
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 12px;
}}
.followups-list li {{
  padding: 12px 14px;
  border-radius: 14px;
  background: var(--surface-dim);
}}
.followups-list p {{ margin: 4px 0 0; font-size: 14px; color: var(--on-surface-variant); }}
.fu-op {{
  font-family: var(--ff-mono);
  font-size: 11px;
  color: var(--primary);
}}
</style>
</head>
<body>
<main class="reader-shell">
  <header class="topbar">
    <div class="brand">
      <strong>boom-drill</strong> &middot; {html.escape(entry.node_id)} &middot;
      {html.escape(entry.flavor.value)} &middot; {html.escape(entry.topology.value)}
    </div>
    <div class="topbar-actions">
      <a class="btn" href="{raw_url}">Raw HTML</a>
      <button id="theme-toggle" class="btn" type="button" aria-label="Toggle color theme">
        Switch Theme
      </button>
    </div>
  </header>

  <nav class="dag-nav" aria-label="Exploration navigation">
    {nav_html}
  </nav>

  <section class="prompt-card" aria-label="Prompt">
    <div class="prompt-label">Prompt:</div>
    <p class="prompt-text">{safe_prompt}</p>
  </section>

  {bridge_html}

  <article class="answer-prose" aria-label="Answer">
    {before_html}
    {intro_section}
    <section class="diagram-stage" aria-label="Interactive Diagram">
      <iframe
        id="diagram-frame"
        title="{safe_title}"
        src="{raw_url}"
        sandbox="allow-scripts allow-same-origin"
        loading="eager"
      ></iframe>
    </section>
    {after_section}
  </article>

  {followups_html}
</main>
<script>
(() => {{
  const NODE_ID = {node_id_json};
  const THEME_KEY = 'boom:preview:theme';
  const STATE_KEY = 'boom:preview:state:' + NODE_ID;
  const frame = document.getElementById('diagram-frame');
  const toggleBtn = document.getElementById('theme-toggle');

  function getPreferredTheme() {{
    try {{
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === 'dark' || saved === 'light') return saved;
    }} catch (_) {{}}
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
      ? 'dark'
      : 'light';
  }}

  function postTheme(theme) {{
    if (!frame || !frame.contentWindow) return;
    frame.contentWindow.postMessage({{ type: 'APPLY_THEME', theme }}, window.location.origin);
  }}

  function applyTheme(theme, persist) {{
    document.documentElement.setAttribute('data-theme', theme);
    if (toggleBtn) {{
      toggleBtn.textContent = theme === 'dark' ? 'Light Mode' : 'Dark Mode';
    }}
    if (persist) {{
      try {{ localStorage.setItem(THEME_KEY, theme); }} catch (_) {{}}
    }}
    postTheme(theme);
  }}

  function syncFallbackHeight() {{
    try {{
      const doc = frame && frame.contentDocument;
      if (!doc || !doc.documentElement) return;
      const measured = Math.max(
        doc.documentElement.scrollHeight || 0,
        doc.body ? doc.body.scrollHeight || 0 : 0
      );
      if (measured > 200) {{
        frame.style.height = Math.min(4000, Math.ceil(measured) + 16) + 'px';
      }}
    }} catch (_) {{}}
  }}

  let currentTheme = getPreferredTheme();
  applyTheme(currentTheme, false);

  if (toggleBtn) {{
    toggleBtn.addEventListener('click', () => {{
      currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
      applyTheme(currentTheme, true);
    }});
  }}

  window.addEventListener('message', (event) => {{
    if (!frame || event.source !== frame.contentWindow) return;
    const data = event.data;
    if (!data || typeof data !== 'object') return;
    if (
      data.type === 'widget-resize'
      && typeof data.height === 'number'
      && Number.isFinite(data.height)
    ) {{
      const clamped = Math.max(280, Math.min(4000, Math.ceil(data.height) + 16));
      frame.style.height = clamped + 'px';
    }} else if (data.type === 'WIDGET_STATE_UPDATE' && data.payload !== undefined) {{
      try {{ localStorage.setItem(STATE_KEY, JSON.stringify(data.payload)); }} catch (_) {{}}
    }}
  }});

  if (frame) {{
    frame.addEventListener('load', () => {{
      postTheme(currentTheme);
      try {{
        const savedState = localStorage.getItem(STATE_KEY);
        if (savedState && frame.contentWindow) {{
          frame.contentWindow.postMessage(
            {{ type: 'RESTORE_STATE', payload: JSON.parse(savedState) }},
            window.location.origin
          );
        }}
      }} catch (_) {{}}
      setTimeout(syncFallbackHeight, 180);
    }});
  }}
}})();
</script>
</body>
</html>
"""


def _render_index_page(entries: dict[str, PreviewEntry], *, token: str | None = None) -> str:
    token_qs = _token_query(token)
    cards: list[str] = []
    for entry in entries.values():
        cards.append(
            '<li class="card">'
            f'<div class="meta">{html.escape(entry.node_id)} &middot; '
            f'depth {entry.depth} &middot; {html.escape(entry.flavor.value)}</div>'
            f'<a class="title" href="/view/{entry.node_id}{token_qs}">'
            f"{html.escape(entry.title)}</a>"
            f"<p>{html.escape(entry.prompt)}</p>"
            "</li>"
        )
    items_html = "".join(cards) or "<li class='card'>No diagrams registered.</li>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>boom-drill preview index</title>
<style>
:root {{
  --surface: #fdfcfc; --surface-bright: #ffffff; --on-surface: #000000;
  --on-surface-variant: rgba(0, 0, 0, 0.65); --primary: #3186ff; --stroke: #e3e3e3;
  color-scheme: light;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --surface: #0f0f0f; --surface-bright: #1c1c1c; --on-surface: #e0e0e0;
    --on-surface-variant: rgba(255, 255, 255, 0.64); --primary: #9dd2ff; --stroke: #2d2f38;
    color-scheme: dark;
  }}
}}
body {{
  margin: 0; padding: 32px 16px; background: var(--surface); color: var(--on-surface);
  font-family: system-ui, -apple-system, 'Inter', sans-serif;
}}
main {{ max-width: 760px; margin: 0 auto; }}
h1 {{ margin-top: 0; font-size: 24px; }}
ul {{ list-style: none; padding: 0; display: grid; gap: 14px; }}
.card {{
  padding: 16px 20px; border-radius: 18px; background: var(--surface-bright);
  border: 1px solid var(--stroke);
}}
.meta {{ font-family: ui-monospace, monospace; font-size: 12px; color: var(--on-surface-variant); }}
.title {{
  display: block; margin: 6px 0; font-size: 18px; font-weight: 600; color: var(--primary);
}}
.card p {{ margin: 0; font-size: 14px; color: var(--on-surface-variant); }}
</style>
</head>
<body>
<main>
  <h1>boom-drill Preview</h1>
  <ul>{items_html}</ul>
</main>
</body>
</html>
"""


class _BoomPreviewHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        preview_server: PreviewServer,
    ) -> None:
        self.preview_server = preview_server
        super().__init__(server_address, handler_cls)


class _PreviewRequestHandler(BaseHTTPRequestHandler):
    server: _BoomPreviewHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_security_headers(self, *, frame_policy: str = "DENY", csp: str | None = None) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", frame_policy)
        if csp:
            self.send_header("Content-Security-Policy", csp)

    def _send_bytes(
        self,
        status: HTTPStatus,
        body: bytes,
        *,
        content_type: str = "text/plain; charset=utf-8",
        frame_policy: str = "DENY",
        csp: str | None = None,
    ) -> None:
        self.send_response(status)
        self._send_security_headers(frame_policy=frame_policy, csp=csp)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _is_valid_host(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.preview_server.port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            allowed.update({"127.0.0.1", "localhost"})
        return host in allowed

    def _validate_path_and_token(self) -> tuple[str | None, HTTPStatus | None, str]:
        raw_path = self.path
        decoded_raw = unquote(raw_path)
        if ".." in raw_path or ".." in decoded_raw or "\\" in decoded_raw or "\x00" in decoded_raw:
            return None, HTTPStatus.BAD_REQUEST, "Bad Request: path traversal rejected"

        parsed = urlsplit(raw_path)
        path = unquote(parsed.path)
        if ".." in path or "\\" in path or "\x00" in path:
            return None, HTTPStatus.BAD_REQUEST, "Bad Request: path traversal rejected"

        query = parse_qs(parsed.query)
        expected_token = self.server.preview_server.token
        provided_token: str | None = query.get("token", [None])[0]

        if path.startswith("/t/"):
            rest = path[3:]
            if "/" in rest:
                path_tok, tail = rest.split("/", 1)
                provided_token = path_tok
                path = "/" + tail
            else:
                provided_token = rest
                path = "/"

        if expected_token is not None and (
            not provided_token or not hmac.compare_digest(provided_token, expected_token)
        ):
            return None, HTTPStatus.FORBIDDEN, "Forbidden: missing or invalid preview token"

        return path, None, ""

    def do_GET(self) -> None:  # noqa: N802
        if not self._is_valid_host():
            self._send_bytes(
                HTTPStatus.FORBIDDEN,
                b"Forbidden: invalid Host header\n",
            )
            return

        path, err_status, err_msg = self._validate_path_and_token()
        if err_status is not None or path is None:
            self._send_bytes(err_status or HTTPStatus.BAD_REQUEST, f"{err_msg}\n".encode())
            return

        ps = self.server.preview_server

        if path == "/health":
            payload = json.dumps({"status": "ok", "nodes": list(ps.entries.keys())}).encode()
            self._send_bytes(
                HTTPStatus.OK,
                payload,
                content_type="application/json; charset=utf-8",
            )
            return

        if path in {"", "/"}:
            body = _render_index_page(ps.entries, token=ps.token).encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                body,
                content_type="text/html; charset=utf-8",
                csp=_SHELL_CSP,
            )
            return

        if path.startswith("/view/"):
            node_id = path[len("/view/") :]
            if not _SAFE_NODE_ID_RE.fullmatch(node_id):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b"Bad Request: invalid node_id\n")
                return
            entry = ps.get_entry(node_id)
            if entry is None:
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found: unknown node_id\n")
                return
            body = render_reader_shell(entry, ps.entries, token=ps.token).encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                body,
                content_type="text/html; charset=utf-8",
                csp=_SHELL_CSP,
            )
            return

        if path.startswith("/raw/"):
            node_id = path[len("/raw/") :]
            if not _SAFE_NODE_ID_RE.fullmatch(node_id):
                self._send_bytes(HTTPStatus.BAD_REQUEST, b"Bad Request: invalid node_id\n")
                return
            entry = ps.get_entry(node_id)
            if entry is None:
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found: unknown node_id\n")
                return
            resolved = ps.resolve_allowed_path(entry.html_path)
            if resolved is None or not resolved.is_file():
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found: artifact unavailable\n")
                return
            raw_bytes = resolved.read_bytes()
            self._send_bytes(
                HTTPStatus.OK,
                raw_bytes,
                content_type="text/html; charset=utf-8",
                frame_policy="SAMEORIGIN",
            )
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found\n")


class PreviewServer:
    """Loopback-only (`127.0.0.1`) preview server for `boom-drill` artifacts & sessions."""

    def __init__(
        self,
        *,
        port: int = 0,
        require_token: bool = False,
        token: str | None = None,
    ) -> None:
        self._requested_port = port
        self._token = token if token is not None else (
            secrets.token_urlsafe(16) if require_token else None
        )
        self._lock = threading.RLock()
        self._entries: dict[str, PreviewEntry] = {}
        self._allowed_roots: list[Path] = []
        self._httpd: _BoomPreviewHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    @property
    def token(self) -> str | None:
        return self._token

    @property
    def port(self) -> int:
        if self._httpd is None:
            return self._requested_port
        return int(self._httpd.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def entries(self) -> dict[str, PreviewEntry]:
        with self._lock:
            return dict(self._entries)

    def get_entry(self, node_id: str) -> PreviewEntry | None:
        with self._lock:
            return self._entries.get(node_id)

    def _add_allowed_root(self, root: Path) -> None:
        resolved = root.resolve()
        if resolved not in self._allowed_roots:
            self._allowed_roots.append(resolved)

    def resolve_allowed_path(self, path: Path) -> Path | None:
        """Resolve a path and enforce `is_relative_to` against registered artifact roots."""
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            return None
        with self._lock:
            for root in self._allowed_roots:
                if resolved.is_relative_to(root):
                    return resolved
        return None

    def register_file(self, html_path: Path) -> PreviewEntry:
        """Parse and register a single interactive HTML artifact."""
        resolved = html_path.resolve(strict=True)
        parsed = parse_artifact_file(resolved)
        entry = PreviewEntry(
            node_id=parsed.node_id,
            title=parsed.title,
            prompt=parsed.prompt,
            answer_markdown=parsed.answer_markdown,
            flavor=parsed.flavor,
            topology=parsed.topology,
            html_path=resolved,
        )
        with self._lock:
            self._add_allowed_root(resolved.parent)
            self._entries[entry.node_id] = entry
        return entry

    def register_directory(self, directory: Path) -> list[PreviewEntry]:
        """Register every ``*.html`` artifact inside a directory."""
        resolved_dir = directory.resolve(strict=True)
        if not resolved_dir.is_dir():
            raise NotADirectoryError(f"Not a directory: {directory}")
        registered: list[PreviewEntry] = []
        with self._lock:
            self._add_allowed_root(resolved_dir)
        for html_file in sorted(resolved_dir.glob("*.html")):
            if html_file.is_file():
                registered.append(self.register_file(html_file))
        return registered

    def register_session(self, session: ExplorationSession) -> list[PreviewEntry]:
        """Register or refresh all nodes from an ``ExplorationSession`` with DAG links."""
        children_by_parent: dict[str, list[str]] = {}
        edge_bridges: dict[str, str] = {}
        for edge in session.edges:
            children_by_parent.setdefault(edge.source_id, []).append(edge.target_id)
            if edge.bridge_statement:
                edge_bridges[edge.target_id] = edge.bridge_statement

        registered: list[PreviewEntry] = []
        with self._lock:
            for node_id, node in session.nodes.items():
                artifact_path = Path(node.diagram_meta.artifact_path)
                resolved_parent = artifact_path.parent.resolve()
                self._add_allowed_root(resolved_parent)

                bridge_stmt: str | None = None
                if (
                    node.relation_decision is not None
                    and node.relation_decision.decision == RelationDecisionKind.ACCEPT_BRIDGED
                    and node.relation_decision.bridge_statement
                ):
                    bridge_stmt = node.relation_decision.bridge_statement
                elif node_id in edge_bridges:
                    bridge_stmt = edge_bridges[node_id]

                entry = PreviewEntry(
                    node_id=node.node_id,
                    title=node.diagram_meta.title,
                    prompt=node.canonical_prompt,
                    answer_markdown=node.answer_markdown,
                    flavor=node.diagram_meta.flavor,
                    topology=node.diagram_meta.topology,
                    html_path=artifact_path,
                    parent_id=node.parent_id,
                    child_ids=list(children_by_parent.get(node.node_id, [])),
                    depth=node.depth,
                    bridge_statement=bridge_stmt,
                    followups=list(node.followups),
                )
                self._entries[node.node_id] = entry
                registered.append(entry)
        return registered

    def url_for(self, node_id: str | None = None) -> str:
        """Build the preview URL for a node (or the index page)."""
        token_qs = _token_query(self._token)
        if node_id is None:
            return f"{self.base_url}/{token_qs}"
        return f"{self.base_url}/view/{node_id}{token_qs}"

    def start(self) -> str:
        """Start the loopback server in a background daemon thread."""
        if self._httpd is not None:
            return self.base_url
        self._stop_event.clear()
        self._httpd = _BoomPreviewHTTPServer(
            ("127.0.0.1", self._requested_port),
            _PreviewRequestHandler,
            self,
        )
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="boom-drill-preview",
            daemon=True,
        )
        self._thread.start()
        return self.base_url

    def serve_forever(self) -> None:
        """Start if needed and block until stopped or interrupted."""
        if self._httpd is None:
            self.start()
        try:
            while not self._stop_event.is_set():
                self._stop_event.wait(timeout=0.5)
        finally:
            self.stop()

    def stop(self) -> None:
        """Shut down the preview server cleanly."""
        self._stop_event.set()
        httpd = self._httpd
        thread = self._thread
        self._httpd = None
        self._thread = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def __enter__(self) -> PreviewServer:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()
