"""POSIX TTY, stdout/stderr stream isolation, color env, and signal handling."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import sys
import threading
from collections.abc import Callable, Mapping
from typing import Any, TextIO

from rich.console import Console

EXIT_OK = 0
EXIT_RUNTIME_ERROR = 1
EXIT_USAGE_ERROR = 2
EXIT_SIGINT = 130
EXIT_SIGTERM = 143


class SigTermInterrupt(BaseException):
    """Raised when the CLI receives POSIX SIGTERM for clean 143 exit."""


def create_stderr_console(
    *,
    env: Mapping[str, str] | None = None,
    file: TextIO | None = None,
) -> Console:
    """Create a Rich console bound strictly to stderr, honoring NO_COLOR/FORCE_COLOR/TERM."""
    active_env = env if env is not None else os.environ
    stream = file if file is not None else sys.stderr

    no_color_env = active_env.get("NO_COLOR", "")
    term = active_env.get("TERM", "").strip().lower()
    force_color_env = active_env.get("FORCE_COLOR") or active_env.get("CLICOLOR_FORCE") or ""

    disable_color = bool(no_color_env) or term == "dumb"
    force_terminal: bool | None = None
    if term == "dumb":
        force_terminal = False
    elif not disable_color and force_color_env.strip().lower() not in {"", "0", "false"}:
        force_terminal = True

    return Console(
        file=stream,
        stderr=(file is None),
        no_color=disable_color,
        force_terminal=force_terminal,
        soft_wrap=True,
    )


def handle_broken_pipe() -> None:
    """Suppress Python's BrokenPipeError shutdown noise on closed downstream pipes."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    except OSError:
        pass


def write_stdout_line(text: str, *, stream: TextIO | None = None) -> None:
    """Write a single plain line to stdout with BrokenPipeError handling."""
    out = stream if stream is not None else sys.stdout
    try:
        out.write(f"{text}\n")
        out.flush()
    except BrokenPipeError:
        handle_broken_pipe()
        raise


def write_stdout_json(data: Any, *, stream: TextIO | None = None) -> None:
    """Serialize machine-readable JSON exclusively to stdout (zero ANSI escapes)."""
    payload = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    write_stdout_line(payload, stream=stream)


def prompt_stderr_line(
    prompt_text: str,
    *,
    stderr_stream: TextIO | None = None,
    stdin_stream: TextIO | None = None,
) -> str | None:
    """Prompt on stderr and read a line from stdin without ever touching stdout.

    Returns ``None`` on EOF.
    """
    err = stderr_stream if stderr_stream is not None else sys.stderr
    inp = stdin_stream if stdin_stream is not None else sys.stdin
    err.write(prompt_text)
    err.flush()
    line = inp.readline()
    if line == "":
        return None
    return line.rstrip("\r\n")


def is_interactive_stdin() -> bool:
    """Return True when stdin is connected to an interactive TTY."""
    try:
        return sys.stdin.isatty()
    except Exception:
        return False


class InterruptController:
    """POSIX SIGINT (double-SIGINT escalation) and SIGTERM context manager."""

    def __init__(
        self,
        *,
        on_interrupt: Callable[[], None] | None = None,
        stderr_console: Console | None = None,
    ) -> None:
        self._on_interrupt = on_interrupt
        self._console = stderr_console
        self._sigint_count = 0
        self._prev_sigint: Any = None
        self._prev_sigterm: Any = None
        self._installed = False

    def _handle_sigint(self, signum: int, frame: Any) -> None:
        self._sigint_count += 1
        if self._sigint_count == 1:
            if self._console is not None:
                self._console.print("\n[yellow]Interrupted (SIGINT). Cleaning up...[/yellow]")
            if self._on_interrupt is not None:
                with contextlib.suppress(Exception):
                    self._on_interrupt()
            raise KeyboardInterrupt
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        os._exit(EXIT_SIGINT)

    def _handle_sigterm(self, signum: int, frame: Any) -> None:
        if self._on_interrupt is not None:
            with contextlib.suppress(Exception):
                self._on_interrupt()
        raise SigTermInterrupt

    def __enter__(self) -> InterruptController:
        if threading.current_thread() is threading.main_thread():
            self._prev_sigint = signal.getsignal(signal.SIGINT)
            self._prev_sigterm = signal.getsignal(signal.SIGTERM)
            signal.signal(signal.SIGINT, self._handle_sigint)
            signal.signal(signal.SIGTERM, self._handle_sigterm)
            self._installed = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._installed and threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGINT, self._prev_sigint)
            signal.signal(signal.SIGTERM, self._prev_sigterm)
            self._installed = False
