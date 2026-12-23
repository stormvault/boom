"""Detached Linux browser launching (xdg-open) with headless/CI/SSH guards."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TextIO

_FALSY_VALUES = {"", "0", "false", "no", "off"}


@dataclass(frozen=True, slots=True)
class BrowserLaunchResult:
    """Outcome of attempting to launch a preview URL in a desktop browser."""

    opened: bool
    url: str
    reason: str
    launcher: str | None = None


def _is_truthy_env(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() not in _FALSY_VALUES


def detect_browser_launcher(env: Mapping[str, str] | None = None) -> str | None:
    """Return the path to `xdg-open` if available on PATH."""
    path_env = (env if env is not None else os.environ).get("PATH")
    return shutil.which("xdg-open", path=path_env)


def can_open_browser(
    *,
    no_open: bool = False,
    env: Mapping[str, str] | None = None,
) -> tuple[bool, str, str | None]:
    """Check whether launching a Linux desktop browser is safe and supported.

    Returns ``(allowed, reason, launcher_path)``.
    """
    active_env = env if env is not None else os.environ

    if no_open:
        return False, "browser auto-open disabled (--no-open)", None

    if _is_truthy_env(active_env.get("CI")):
        return False, "CI environment detected; skipping browser launch", None

    has_display = bool(active_env.get("WAYLAND_DISPLAY") or active_env.get("DISPLAY"))
    is_ssh = bool(active_env.get("SSH_CONNECTION") or active_env.get("SSH_TTY"))

    if is_ssh and not has_display:
        return False, "SSH session without DISPLAY/WAYLAND_DISPLAY; skipping browser launch", None

    if not has_display:
        return False, "no DISPLAY or WAYLAND_DISPLAY set; skipping browser launch", None

    launcher = detect_browser_launcher(active_env)
    if not launcher:
        return False, "xdg-open not found on PATH; open the URL manually", None

    return True, "desktop display and xdg-open available", launcher


def open_in_browser(
    url: str,
    *,
    no_open: bool = False,
    env: Mapping[str, str] | None = None,
    stderr: TextIO | None = None,
    print_url: bool = True,
) -> BrowserLaunchResult:
    """Print preview URL to stderr and detach ``xdg-open`` when desktop display is active.

    Never writes to stdout. Spawns ``xdg-open`` detached in its own POSIX session with
    stdio bound to ``DEVNULL`` so browser warnings cannot corrupt the terminal and CLI
    ``SIGINT`` cannot kill the user's browser.
    """
    err_stream = stderr if stderr is not None else sys.stderr
    allowed, reason, launcher = can_open_browser(no_open=no_open, env=env)

    if print_url:
        err_stream.write(f"Preview URL: {url}\n")
        err_stream.flush()

    if not allowed or launcher is None:
        return BrowserLaunchResult(opened=False, url=url, reason=reason, launcher=launcher)

    try:
        subprocess.Popen(
            [launcher, url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as exc:
        return BrowserLaunchResult(
            opened=False,
            url=url,
            reason=f"failed to invoke {launcher}: {exc}",
            launcher=launcher,
        )

    return BrowserLaunchResult(
        opened=True,
        url=url,
        reason=f"launched detached via {launcher}",
        launcher=launcher,
    )
