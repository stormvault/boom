"""Packer assembling canonical Prompt/Answer comments + Portable Luminous HTML artifacts."""

from __future__ import annotations

import html
import re

from boom_drill.corpus.parser import (
    NODE_ID_RE,
    clean_citation_artifacts,
    sanitize_comment_body,
)
from boom_drill.html.runtime import (
    build_csp_content,
    build_page_vault_js,
    build_portable_css,
    build_theme_init_js,
    render_portable_body_runtime,
)
from boom_drill.models.domain import GeneratedWidgetPayload

_RANGE_INPUT_RE = re.compile(r"""<input\b[^>]*\btype\s*=\s*["']range["']""", re.IGNORECASE)
_CLOSING_SCRIPT_RE = re.compile(r"</script", re.IGNORECASE)
_CLOSING_STYLE_RE = re.compile(r"</style", re.IGNORECASE)


def _escape_style_body(css: str) -> str:
    return _CLOSING_STYLE_RE.sub(r"<\/style", css.strip())


def _escape_script_body(js: str) -> str:
    return _CLOSING_SCRIPT_RE.sub(r"<\/script", js.strip())


def pack_portable_artifact(
    node_id: str,
    canonical_prompt: str,
    answer_markdown: str,
    widget: GeneratedWidgetPayload,
    *,
    offline_html: bool = False,
) -> str:
    """Pack a `portable_v1` self-contained Prompt/Answer interactive HTML/SVG artifact."""
    if not NODE_ID_RE.fullmatch(node_id):
        raise ValueError(f"Invalid 16-hex node_id: {node_id!r}")

    safe_prompt = sanitize_comment_body(canonical_prompt)
    safe_answer = sanitize_comment_body(clean_citation_artifacts(answer_markdown))
    escaped_title = html.escape(widget.title.strip(), quote=False)
    csp_content = build_csp_content(offline_html=offline_html)
    portable_css = build_portable_css(offline_html=offline_html)
    widget_css = _escape_style_body(widget.widget_css)
    widget_html = widget.widget_html.strip()
    widget_js = _escape_script_body(widget.widget_js)
    has_range = bool(_RANGE_INPUT_RE.search(widget_html))
    body_runtime = render_portable_body_runtime(include_slider_normalizer=has_range)

    return (
        f"<!-- Prompt:\n{safe_prompt}\n-->\n"
        f"<!-- Answer:\n{safe_answer}\n-->\n"
        "<!DOCTYPE html>\n"
        f'<html lang="en" data-boom-flavor="portable_v1" '
        f'data-boom-node-id="{node_id}" '
        f'data-boom-topology="{widget.topology.value}">\n'
        "<head>\n"
        '<meta charset="UTF-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        '<meta http-equiv="x-dns-prefetch-control" content="off">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{csp_content}">\n'
        f"<title>{escaped_title}</title>\n"
        f'<style id="boom-lumi-tokens">\n{portable_css}\n</style>\n'
        f'<style id="boom-widget-style">\n{widget_css}\n</style>\n'
        f'<script id="boom-theme-init">\n{build_theme_init_js()}\n</script>\n'
        f'<script id="boom-page-vault">\n{build_page_vault_js()}\n</script>\n'
        "</head>\n"
        "<body>\n"
        f"{widget_html}\n"
        f'<script id="boom-widget-script">\n{widget_js}\n</script>\n'
        f"{body_runtime}\n"
        "</body>\n"
        "</html>\n"
    )


__all__ = ["pack_portable_artifact"]
