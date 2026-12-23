"""Linux-native runtime helpers (XDG directories, atomic I/O, credentials)."""

from boom_drill.linux.credentials import (
    GeminiCredentials,
    resolve_gemini_credentials,
    save_xdg_credentials,
    scrub_secrets,
)
from boom_drill.linux.fs import atomic_write_bytes, atomic_write_text, file_lock
from boom_drill.linux.xdg import (
    DEFAULT_APP_NAME,
    cache_dir,
    config_dir,
    data_dir,
    runtime_dir,
    state_dir,
)

__all__ = [
    "DEFAULT_APP_NAME",
    "GeminiCredentials",
    "atomic_write_bytes",
    "atomic_write_text",
    "cache_dir",
    "config_dir",
    "data_dir",
    "file_lock",
    "resolve_gemini_credentials",
    "runtime_dir",
    "save_xdg_credentials",
    "scrub_secrets",
    "state_dir",
]
