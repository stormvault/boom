"""Tests for Linux XDG paths, atomic filesystem writes, flock, and credential resolution."""

from __future__ import annotations

import fcntl
import json
import os
import stat
from pathlib import Path
from unittest.mock import patch

import pytest

from boom_drill.linux.credentials import (
    resolve_gemini_credentials,
    save_xdg_credentials,
    scrub_secrets,
)
from boom_drill.linux.fs import atomic_write_bytes, atomic_write_text, file_lock
from boom_drill.linux.xdg import cache_dir, config_dir, data_dir, runtime_dir, state_dir


def test_xdg_respects_absolute_env_and_mode_0700(tmp_path: Path) -> None:
    env = {
        "HOME": str(tmp_path / "home"),
        "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
    }
    cfg = config_dir(env=env)
    dat = data_dir(env=env)
    stt = state_dir(env=env)
    cch = cache_dir(env=env)

    assert cfg == tmp_path / "cfg" / "boom-drill"
    assert dat == tmp_path / "data" / "boom-drill"
    assert stt == tmp_path / "state" / "boom-drill"
    assert cch == tmp_path / "cache" / "boom-drill"

    for d in (cfg, dat, stt, cch):
        assert d.is_dir()
        assert stat.S_IMODE(os.lstat(d).st_mode) == 0o700


def test_xdg_ignores_empty_and_relative_values(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": "",
        "XDG_DATA_HOME": "relative/data",
        "XDG_STATE_HOME": "./relative/state",
        "XDG_CACHE_HOME": "../escape",
    }
    assert config_dir(env=env, create=False) == home / ".config" / "boom-drill"
    assert data_dir(env=env, create=False) == home / ".local" / "share" / "boom-drill"
    assert state_dir(env=env, create=False) == home / ".local" / "state" / "boom-drill"
    assert cache_dir(env=env, create=False) == home / ".cache" / "boom-drill"


def test_runtime_dir_validates_ownership_and_permissions(tmp_path: Path) -> None:
    good_rt = tmp_path / "good_rt"
    good_rt.mkdir(mode=0o700)
    os.chmod(good_rt, 0o700)
    resolved = runtime_dir(env={"XDG_RUNTIME_DIR": str(good_rt)})
    assert resolved == good_rt / "boom-drill"
    assert stat.S_IMODE(os.lstat(resolved).st_mode) == 0o700

    # World-accessible runtime dir must be rejected in favor of a secure 0700 fallback
    bad_rt = tmp_path / "bad_rt"
    bad_rt.mkdir(mode=0o755)
    os.chmod(bad_rt, 0o755)
    fallback = runtime_dir(app_name="boom-drill-test-fb", env={"XDG_RUNTIME_DIR": str(bad_rt)})
    assert fallback != bad_rt / "boom-drill-test-fb"
    assert fallback.name.startswith("boom-drill-test-fb-")
    assert stat.S_IMODE(os.lstat(fallback).st_mode) == 0o700
    fallback.rmdir()


def test_atomic_write_permissions_and_cleanup_on_failure(tmp_path: Path) -> None:
    target = tmp_path / "sub" / "secret.json"
    atomic_write_text(target, '{"ok": true}\n', mode=0o600)
    assert target.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert stat.S_IMODE(os.lstat(target).st_mode) == 0o600
    assert list(target.parent.glob(".*.tmp")) == []

    # Atomic replace preserves old file if os.replace fails and removes temp file
    with (
        patch("boom_drill.linux.fs.os.replace", side_effect=OSError("simulated failure")),
        pytest.raises(OSError, match="simulated failure"),
    ):
        atomic_write_bytes(target, b"corrupted", mode=0o600)

    assert target.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert list(target.parent.glob(".*.tmp")) == []


def test_file_lock_mutual_exclusion(tmp_path: Path) -> None:
    lock_path = tmp_path / "state.lock"
    with file_lock(lock_path):
        fd = os.open(lock_path, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)

    # After exiting context manager, non-blocking lock succeeds
    fd2 = os.open(lock_path, os.O_RDWR)
    try:
        fcntl.flock(fd2, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd2, fcntl.LOCK_UN)
    finally:
        os.close(fd2)


def test_credentials_precedence_and_0600_guard(tmp_path: Path) -> None:
    env_base = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    cred_path = save_xdg_credentials("AIzaSyFileKey1234567890123456", env=env_base)
    assert stat.S_IMODE(os.lstat(cred_path).st_mode) == 0o600

    # 1. XDG file used when keyring disabled and env empty
    from_file = resolve_gemini_credentials(env=env_base, use_keyring=False)
    assert from_file.source == "xdg_credentials_file"
    assert from_file.is_configured is True
    assert from_file.api_key is not None
    assert from_file.api_key.get_secret_value() == "AIzaSyFileKey1234567890123456"
    assert "AIzaSyFileKey1234567890123456" not in repr(from_file)

    # 2. GEMINI_API_KEY takes precedence over XDG file
    from_env = resolve_gemini_credentials(
        env={**env_base, "GEMINI_API_KEY": "AIzaSyEnvKey9876543210987654"},
        use_keyring=False,
    )
    assert from_env.source == "env:GEMINI_API_KEY"
    assert from_env.api_key is not None
    assert from_env.api_key.get_secret_value() == "AIzaSyEnvKey9876543210987654"

    # 3. Keyring takes precedence over env
    with patch(
        "boom_drill.linux.credentials._read_keyring_secret",
        return_value="AIzaSyKeyringSecret000000000",
    ):
        from_kr = resolve_gemini_credentials(
            env={**env_base, "GEMINI_API_KEY": "AIzaSyEnvKey9876543210987654"},
            use_keyring=True,
        )
    assert from_kr.source == "keyring"
    assert from_kr.api_key is not None
    assert from_kr.api_key.get_secret_value() == "AIzaSyKeyringSecret000000000"

    # 4. Vertex ADC env works without API key
    vertex = resolve_gemini_credentials(
        env={
            "HOME": str(tmp_path / "empty_home"),
            "XDG_CONFIG_HOME": str(tmp_path / "empty_cfg"),
            "GOOGLE_GENAI_USE_VERTEXAI": "true",
            "GOOGLE_CLOUD_PROJECT": "my-proj",
            "GOOGLE_CLOUD_LOCATION": "us-central1",
        },
        use_keyring=False,
    )
    assert vertex.use_vertexai is True
    assert vertex.project == "my-proj"
    assert vertex.location == "us-central1"
    assert vertex.source == "env:vertex"

    # 5. Insecure 0644 credentials.json is rejected
    bad_cred = tmp_path / "bad_creds.json"
    bad_cred.write_text(json.dumps({"gemini_api_key": "AIzaSyBadPerms12345678901234"}), "utf-8")
    os.chmod(bad_cred, 0o644)
    with pytest.raises(PermissionError, match="chmod 600"):
        resolve_gemini_credentials(env={}, config_path=bad_cred, use_keyring=False)

    # 6. Unconfigured returns source="none"
    none_cred = resolve_gemini_credentials(
        env={"HOME": str(tmp_path / "no_creds"), "XDG_CONFIG_HOME": str(tmp_path / "no_cfg")},
        use_keyring=False,
    )
    assert none_cred.is_configured is False
    assert none_cred.source == "none"


def test_scrub_secrets_redacts_keys_and_tokens() -> None:
    raw = (
        "Failed with key=AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz "
        "Authorization: Bearer ya29.super-secret-token "
        "GEMINI_API_KEY=plain_secret_value "
        '{"gemini_api_key": "json-secret-123"} '
        "custom=my-extra-secret-999"
    )
    cleaned = scrub_secrets(raw, extra_secrets=["my-extra-secret-999"])
    for leaked in (
        "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz",
        "ya29.super-secret-token",
        "plain_secret_value",
        "json-secret-123",
        "my-extra-secret-999",
    ):
        assert leaked not in cleaned
    assert cleaned.count("[REDACTED]") >= 5
