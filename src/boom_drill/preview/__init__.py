"""Loopback HTTP preview server and Linux browser launcher for boom-drill."""

from __future__ import annotations

from boom_drill.preview.browser import (
    BrowserLaunchResult,
    can_open_browser,
    detect_browser_launcher,
    open_in_browser,
)
from boom_drill.preview.server import (
    PreviewEntry,
    PreviewServer,
    render_reader_shell,
    split_answer_at_widget_slot,
)

__all__ = [
    "BrowserLaunchResult",
    "PreviewEntry",
    "PreviewServer",
    "can_open_browser",
    "detect_browser_launcher",
    "open_in_browser",
    "render_reader_shell",
    "split_answer_at_widget_slot",
]
