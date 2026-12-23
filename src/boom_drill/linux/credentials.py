"""Linux credential resolution (keyring -> env -> 0600 XDG file) and secret scrubbing."""

from __future__ import annotations

import json
import os
import re
import stat
from collections.abc import Iterable, Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict, SecretStr

from boom_drill.linux.fs import atomic_write_text
from boom_drill.linux.xdg import DEFAULT_APP_NAME, config_dir

_TRUTHY_ENV = {"1", "true", "yes", "on"}

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED]"),
    (re.compile(r"\bsk-[0-9A-Za-z\-_]{16,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-~+/]+=*"), r"\1[REDACTED]"),
    (
        re.compile(r"(?i)\b((?:GEMINI|GOOGLE)_API_KEY\s*=\s*)[^\s'\"`]+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r'(?i)("(?:\w*_)?api_key"\s*:\s*")[^"]+(")'),
        r"\1[REDACTED]\2",
    ),
)


class GeminiCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: SecretStr | None = None
    use_vertexai: bool = False
    project: str | None = None
    location: str | None = None
    source: str = "none"

    @property
    def is_configured(self) -> bool:
        return self.api_key is not None or self.use_vertexai


def _read_keyring_secret(service: str, username: str) -> str | None:
    try:
        import keyring  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        value = keyring.get_password(service, username)
    except Exception:
        return None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _read_xdg_credentials_file(path: Path) -> GeminiCredentials | None:
    if not path.exists():
        return None
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise PermissionError(f"Credentials file {path} must be a regular file")
    if (st.st_mode & 0o077) != 0:
        raise PermissionError(
            f"Credentials file {path} has insecure permissions "
            f"({oct(stat.S_IMODE(st.st_mode))}); run `chmod 600 {path}`"
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Credentials file {path} must contain a JSON object")

    raw_key = data.get("gemini_api_key") or data.get("api_key")
    if isinstance(raw_key, str) and raw_key.strip():
        return GeminiCredentials(
            api_key=SecretStr(raw_key.strip()),
            use_vertexai=bool(data.get("use_vertexai", False)),
            project=data.get("project") or None,
            location=data.get("location") or None,
            source="xdg_credentials_file",
        )
    if data.get("use_vertexai"):
        return GeminiCredentials(
            use_vertexai=True,
            project=data.get("project") or None,
            location=data.get("location") or None,
            source="xdg_credentials_file",
        )
    return None


def resolve_gemini_credentials(
    *,
    env: Mapping[str, str] | None = None,
    config_path: Path | None = None,
    use_keyring: bool = True,
    app_name: str = DEFAULT_APP_NAME,
    keyring_service: str = DEFAULT_APP_NAME,
    keyring_username: str = "gemini_api_key",
) -> GeminiCredentials:
    """Resolve Gemini credentials in precedence order: keyring -> env -> 0600 XDG file."""
    resolved_env = os.environ if env is None else env

    if use_keyring:
        kr_secret = _read_keyring_secret(keyring_service, keyring_username)
        if kr_secret:
            return GeminiCredentials(
                api_key=SecretStr(kr_secret),
                source="keyring",
            )

    for var_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = resolved_env.get(var_name, "").strip()
        if val:
            return GeminiCredentials(
                api_key=SecretStr(val),
                source=f"env:{var_name}",
            )

    vertex_flag = resolved_env.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower()
    if vertex_flag in _TRUTHY_ENV:
        return GeminiCredentials(
            use_vertexai=True,
            project=resolved_env.get("GOOGLE_CLOUD_PROJECT", "").strip() or None,
            location=resolved_env.get("GOOGLE_CLOUD_LOCATION", "").strip() or None,
            source="env:vertex",
        )

    cred_path = (
        Path(config_path)
        if config_path is not None
        else config_dir(app_name=app_name, env=resolved_env, create=False) / "credentials.json"
    )
    from_file = _read_xdg_credentials_file(cred_path)
    if from_file is not None:
        return from_file

    return GeminiCredentials(source="none")


def save_xdg_credentials(
    api_key: str,
    *,
    config_path: Path | None = None,
    env: Mapping[str, str] | None = None,
    app_name: str = DEFAULT_APP_NAME,
) -> Path:
    """Persist a Gemini API key to a strict 0600 XDG credentials.json file."""
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError("API key must not be empty")
    target = (
        Path(config_path)
        if config_path is not None
        else config_dir(app_name=app_name, env=env, create=True) / "credentials.json"
    )
    payload = json.dumps({"gemini_api_key": cleaned}, indent=2) + "\n"
    return atomic_write_text(target, payload, mode=0o600)


def scrub_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Redact API keys, bearer tokens, and explicit secrets from log or diagnostic text."""
    result = text
    for secret in extra_secrets:
        if secret and len(secret) >= 6:
            result = result.replace(secret, "[REDACTED]")
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


__all__ = [
    "GeminiCredentials",
    "resolve_gemini_credentials",
    "save_xdg_credentials",
    "scrub_secrets",
]
