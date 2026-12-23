"""Strict XDG Base Directory v0.8 path resolution for modern Linux."""

from __future__ import annotations

import os
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path

DEFAULT_APP_NAME = "boom-drill"

_FALLBACK_RUNTIME_DIRS: dict[tuple[str, int], Path] = {}


def _get_env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def _resolve_home(env: Mapping[str, str]) -> Path:
    raw_home = env.get("HOME", "")
    if raw_home and os.path.isabs(raw_home):
        return Path(raw_home)
    return Path.home()


def _resolve_xdg_base(
    var_name: str,
    default_relative: Path,
    env: Mapping[str, str],
) -> Path:
    """Resolve an XDG_*_HOME directory, ignoring empty or relative values per XDG v0.8."""
    raw = env.get(var_name, "")
    if raw and os.path.isabs(raw):
        return Path(raw)
    return _resolve_home(env) / default_relative


def _ensure_private_dir(path: Path, mode: int = 0o700) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=mode)
    os.chmod(path, mode)
    return path


def config_dir(
    app_name: str = DEFAULT_APP_NAME,
    env: Mapping[str, str] | None = None,
    *,
    create: bool = True,
) -> Path:
    """Return `$XDG_CONFIG_HOME/<app_name>` (default `~/.config/<app_name>`), mode 0700."""
    resolved_env = _get_env(env)
    target = _resolve_xdg_base("XDG_CONFIG_HOME", Path(".config"), resolved_env) / app_name
    return _ensure_private_dir(target, 0o700) if create else target


def data_dir(
    app_name: str = DEFAULT_APP_NAME,
    env: Mapping[str, str] | None = None,
    *,
    create: bool = True,
) -> Path:
    """Return `$XDG_DATA_HOME/<app_name>` (default `~/.local/share/<app_name>`), mode 0700."""
    resolved_env = _get_env(env)
    target = _resolve_xdg_base("XDG_DATA_HOME", Path(".local") / "share", resolved_env) / app_name
    return _ensure_private_dir(target, 0o700) if create else target


def state_dir(
    app_name: str = DEFAULT_APP_NAME,
    env: Mapping[str, str] | None = None,
    *,
    create: bool = True,
) -> Path:
    """Return `$XDG_STATE_HOME/<app_name>` (default `~/.local/state/<app_name>`), mode 0700."""
    resolved_env = _get_env(env)
    target = _resolve_xdg_base("XDG_STATE_HOME", Path(".local") / "state", resolved_env) / app_name
    return _ensure_private_dir(target, 0o700) if create else target


def cache_dir(
    app_name: str = DEFAULT_APP_NAME,
    env: Mapping[str, str] | None = None,
    *,
    create: bool = True,
) -> Path:
    """Return `$XDG_CACHE_HOME/<app_name>` (default `~/.cache/<app_name>`), mode 0700."""
    resolved_env = _get_env(env)
    target = _resolve_xdg_base("XDG_CACHE_HOME", Path(".cache"), resolved_env) / app_name
    return _ensure_private_dir(target, 0o700) if create else target


def _is_secure_owned_dir(path: Path, uid: int) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return (
        stat.S_ISDIR(st.st_mode)
        and st.st_uid == uid
        and (st.st_mode & 0o077) == 0
    )


def runtime_dir(
    app_name: str = DEFAULT_APP_NAME,
    env: Mapping[str, str] | None = None,
    *,
    create: bool = True,
) -> Path:
    """Return verified `$XDG_RUNTIME_DIR/<app_name>` or a secure 0700 fallback temp directory."""
    resolved_env = _get_env(env)
    uid = os.getuid()
    raw_runtime = resolved_env.get("XDG_RUNTIME_DIR", "")
    if raw_runtime and os.path.isabs(raw_runtime):
        base = Path(raw_runtime)
        if _is_secure_owned_dir(base, uid):
            target = base / app_name
            return _ensure_private_dir(target, 0o700) if create else target

    cache_key = (app_name, uid)
    cached = _FALLBACK_RUNTIME_DIRS.get(cache_key)
    if cached is not None and _is_secure_owned_dir(cached, uid):
        return cached

    fallback = Path(tempfile.mkdtemp(prefix=f"{app_name}-"))
    os.chmod(fallback, 0o700)
    _FALLBACK_RUNTIME_DIRS[cache_key] = fallback
    return fallback


__all__ = [
    "DEFAULT_APP_NAME",
    "cache_dir",
    "config_dir",
    "data_dir",
    "runtime_dir",
    "state_dir",
]
