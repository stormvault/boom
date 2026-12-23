"""Antigravity CLI (`agy` v1.6.2) backend driver targeting Gemini 4 Neon (XHIGH)."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from boom_drill.backends.base import (
    BackendConfig,
    BackendError,
    BackendHealth,
    BackendTimeoutError,
    BackendUnavailableError,
    BaseNeonBackend,
    ProgressCallback,
    StructuredOutputError,
    WireGenerateNodeOutput,
    WireRelationGateOutput,
    WireSeedExpandOutput,
)
from boom_drill.linux.credentials import scrub_secrets
from boom_drill.models.domain import (
    GenerateNodeRequest,
    GenerateNodeResponse,
    RelationGateRequest,
    RelationGateResponse,
    SeedExpandRequest,
    SeedExpandResponse,
    ThinkingLevel,
    TokenUsage,
)
from boom_drill.prompts.templates import (
    build_generate_node_prompts,
    build_relation_gate_prompts,
    build_seed_expand_prompts,
)

TModel = TypeVar("TModel", bound=BaseModel)

DEFAULT_AGY_NEON_MODEL = "gemini-4-neon-xhigh"
PRINT_JSON_MAX_PROMPT_BYTES = 65_536
SUBPROCESS_STREAM_LIMIT = 16 * 1024 * 1024  # 16 MiB to avoid asyncio 64 KiB line limit
_EFFORT_SUFFIXES = ("-low", "-medium", "-high", "-xhigh", "-max")


def find_agy_binary(explicit: str | None = None) -> str | None:
    """Locate the `agy` binary via explicit path, PATH, or ~/.local/bin/agy."""
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
        found = shutil.which(explicit)
        return found

    found = shutil.which("agy")
    if found:
        return found

    local_bin = Path.home() / ".local" / "bin" / "agy"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return str(local_bin)
    return None


def is_agy_authenticated(agy_bin: str, timeout: float = 5.0) -> bool:
    """Return True iff `agy login --status` exits 0."""
    try:
        proc = subprocess.run(
            [agy_bin, "login", "--status"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def build_model_flags(
    model: str | None,
    thinking_level: ThinkingLevel = ThinkingLevel.XHIGH,
) -> list[str]:
    """Construct non-conflicting `--model` / `--effort` flags for `agy` v1.6.2.

    - Default (`model=None`): `["--model", f"gemini-4-neon-{thinking_level.value}"]`
      (i.e. `--model gemini-4-neon-xhigh` at XHIGH) without redundant `--effort`.
    - Effort-suffixed slug (e.g. `gemini-4-neon-xhigh`): passes `--model <slug>` ONLY
      so a conflicting `--effort` is never emitted.
    - Base model slug (e.g. `gemini-4-neon`): passes `--model <slug> --effort <level>`.
    """
    if not model:
        return ["--model", f"gemini-4-neon-{thinking_level.value}"]

    cleaned = model.strip()
    lower = cleaned.lower()
    if any(lower.endswith(suffix) for suffix in _EFFORT_SUFFIXES):
        return ["--model", cleaned]
    return ["--model", cleaned, "--effort", thinking_level.value]


def inline_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Recursively inline `#/$defs/...` references and strip `$defs` for `agy --json-schema`.

    `agy` v1.6.2's `finish` tool validator does not dereference JSON Schema `$defs`/`$ref`
    entries emitted by Pydantic v2's `model_json_schema()`, causing repeated validation
    errors. Inlining all local definitions produces an equivalent self-contained schema.
    """
    defs: dict[str, Any] = {}
    raw_defs = schema.get("$defs")
    if isinstance(raw_defs, dict):
        defs = raw_defs

    def _resolve(node: Any, seen: frozenset[str]) -> Any:
        if isinstance(node, list):
            return [_resolve(item, seen) for item in node]
        if not isinstance(node, dict):
            return node

        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            def_name = ref[len("#/$defs/") :]
            if def_name in defs and def_name not in seen:
                target = copy.deepcopy(defs[def_name])
                if isinstance(target, dict):
                    merged = {
                        **target,
                        **{k: v for k, v in node.items() if k != "$ref"},
                    }
                    return _resolve(merged, seen | {def_name})
                return _resolve(target, seen | {def_name})

        result: dict[str, Any] = {}
        for key, value in node.items():
            if key == "$defs":
                continue
            result[key] = _resolve(value, seen)
        return result

    resolved = _resolve(schema, frozenset())
    assert isinstance(resolved, dict)
    return resolved


def build_lockdown_settings(*, allow_tools: bool = False) -> str:
    """Return compact JSON for `--settings` locking `agy` to read-only generation."""
    if allow_tools:
        payload: dict[str, Any] = {"disableSlashCommands": True}
    else:
        payload = {
            "toolPermission": "strict",
            "disableSlashCommands": True,
            "permissions": {
                "deny": ["command(*)", "write_file(*)"],
            },
        }
    return json.dumps(payload, separators=(",", ":"))


class AgyCliBackend(BaseNeonBackend):
    """Gemini 4 Neon (XHIGH) driver backed by the local `agy` CLI subprocess."""

    def __init__(
        self,
        config: BackendConfig | None = None,
        *,
        progress_callback: ProgressCallback | None = None,
        sigint_grace: float = 3.0,
        sigterm_grace: float = 2.0,
    ) -> None:
        self.config = config or BackendConfig(backend="agy")
        self.progress_callback = progress_callback
        self.sigint_grace = sigint_grace
        self.sigterm_grace = sigterm_grace
        self._active_procs: set[asyncio.subprocess.Process] = set()

    @property
    def name(self) -> str:
        return "agy"

    @property
    def resolved_model_label(self) -> str:
        if self.config.model:
            return self.config.model
        return f"gemini-4-neon-{self.config.thinking_level.value}"

    def build_command(
        self,
        *,
        agy_bin: str,
        schema_path: Path,
        combined_prompt: str,
    ) -> tuple[list[str], str]:
        """Build exact CLI argv and return `(argv, effective_transport)`.

        Automatically upgrades `print_json` to `stream_json` when the prompt exceeds
        64 KiB so Linux `MAX_ARG_STRLEN` (128 KiB) is never approached.
        """
        model_flags = build_model_flags(self.config.model, self.config.thinking_level)
        settings_json = build_lockdown_settings(allow_tools=self.config.agy_allow_tools)

        use_print = (
            self.config.agy_transport == "print_json"
            and len(combined_prompt.encode("utf-8")) < PRINT_JSON_MAX_PROMPT_BYTES
        )

        if use_print:
            timeout_arg = f"{max(1, int(self.config.timeout_seconds))}s"
            argv = [
                agy_bin,
                f"-p={combined_prompt}",
                *model_flags,
                "--output-format",
                "json",
                "--json-schema",
                str(schema_path),
                "--print-timeout",
                timeout_arg,
                "--disable-slash-commands",
                "--no-server",
                "--settings",
                settings_json,
            ]
            return argv, "print_json"

        argv = [
            agy_bin,
            *model_flags,
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--json-schema",
            str(schema_path),
            "--disable-slash-commands",
            "--no-server",
            "--settings",
            settings_json,
        ]
        return argv, "stream_json"

    async def check_health(self) -> BackendHealth:
        """Check binary availability, `agy login --status`, version, and `agy usage --json`."""
        agy_bin = find_agy_binary(self.config.agy_bin)
        if not agy_bin:
            return BackendHealth(
                backend=self.name,
                available=False,
                model=self.resolved_model_label,
                thinking_level=self.config.thinking_level,
                auth_status="binary_missing",
                error="agy binary not found on PATH or at ~/.local/bin/agy.",
            )

        version_out = await self._run_quick_cmd([agy_bin, "--version"], timeout=5.0)
        version = version_out[1].strip() if version_out[0] == 0 and version_out[1].strip() else None

        login_rc, login_out, login_err = await self._run_quick_cmd(
            [agy_bin, "login", "--status"], timeout=10.0
        )
        auth_text = (login_out or login_err).strip()
        if login_rc != 0:
            return BackendHealth(
                backend=self.name,
                available=False,
                model=self.resolved_model_label,
                thinking_level=self.config.thinking_level,
                auth_status=auth_text or "unauthenticated",
                version=version,
                details={"binary": agy_bin},
                error="agy is not signed in. Run `agy login` to authenticate.",
            )

        details: dict[str, Any] = {"binary": agy_bin}
        usage_rc, usage_out, _ = await self._run_quick_cmd(
            [agy_bin, "usage", "--json"], timeout=10.0
        )
        if usage_rc == 0 and usage_out.strip():
            try:
                details["usage"] = json.loads(usage_out)
            except json.JSONDecodeError:
                details["usage_raw"] = usage_out.strip()[:400]

        return BackendHealth(
            backend=self.name,
            available=True,
            model=self.resolved_model_label,
            thinking_level=self.config.thinking_level,
            auth_status=auth_text or "authenticated",
            version=version,
            details=details,
        )

    async def expand_seed(self, request: SeedExpandRequest) -> SeedExpandResponse:
        system, user = build_seed_expand_prompts(request)
        parsed, usage = await self._invoke_structured(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireSeedExpandOutput,
        )
        return parsed.to_response(usage=usage)

    async def evaluate_relation(
        self, request: RelationGateRequest
    ) -> RelationGateResponse:
        system, user = build_relation_gate_prompts(request)
        parsed, usage = await self._invoke_structured(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireRelationGateOutput,
        )
        return parsed.to_response(usage=usage)

    async def generate_node(
        self, request: GenerateNodeRequest
    ) -> GenerateNodeResponse:
        system, user = build_generate_node_prompts(request)
        parsed, usage = await self._invoke_structured(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireGenerateNodeOutput,
        )
        return parsed.to_response(usage=usage)

    async def aclose(self) -> None:
        procs = list(self._active_procs)
        for proc in procs:
            await self._terminate_process_group(proc)
        self._active_procs.clear()

    async def _invoke_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        wire_model: type[TModel],
    ) -> tuple[TModel, TokenUsage]:
        agy_bin = find_agy_binary(self.config.agy_bin)
        if not agy_bin:
            raise BackendUnavailableError(
                "agy binary not found on PATH or at ~/.local/bin/agy."
            )

        combined_prompt = f"{system_instruction}\n\n---\n\n{user_prompt}"
        inlined_schema = inline_json_schema(wire_model.model_json_schema())
        schema_json = json.dumps(inlined_schema, ensure_ascii=False)

        fd, tmp_name = tempfile.mkstemp(prefix="boom-agy-schema-", suffix=".json")
        schema_path = Path(tmp_name)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(schema_json)

            argv, transport = self.build_command(
                agy_bin=agy_bin,
                schema_path=schema_path,
                combined_prompt=combined_prompt,
            )
            t0 = time.monotonic()
            envelope = await self._run_subprocess(
                argv=argv,
                transport=transport,
                combined_prompt=combined_prompt,
            )
            elapsed = time.monotonic() - t0
            return self._parse_result_envelope(envelope, wire_model, elapsed)
        finally:
            schema_path.unlink(missing_ok=True)

    async def _run_subprocess(
        self,
        *,
        argv: list[str],
        transport: str,
        combined_prompt: str,
    ) -> dict[str, Any]:
        stdin_mode = (
            asyncio.subprocess.PIPE
            if transport == "stream_json"
            else asyncio.subprocess.DEVNULL
        )
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=stdin_mode,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
            limit=SUBPROCESS_STREAM_LIMIT,
        )
        self._active_procs.add(proc)
        try:
            if transport == "stream_json":
                return await asyncio.wait_for(
                    self._communicate_stream_json(proc, combined_prompt),
                    timeout=self.config.timeout_seconds,
                )
            return await asyncio.wait_for(
                self._communicate_print_json(proc),
                timeout=self.config.timeout_seconds,
            )
        except TimeoutError as exc:
            await self._terminate_process_group(proc)
            raise BackendTimeoutError(
                f"agy timed out after {self.config.timeout_seconds:.1f}s."
            ) from exc
        except asyncio.CancelledError:
            await self._terminate_process_group(proc)
            raise
        finally:
            self._active_procs.discard(proc)
            if proc.returncode is None:
                await self._terminate_process_group(proc)

    async def _communicate_stream_json(
        self,
        proc: asyncio.subprocess.Process,
        combined_prompt: str,
    ) -> dict[str, Any]:
        assert proc.stdin is not None
        assert proc.stdout is not None
        assert proc.stderr is not None

        user_event = {"event": "user", "message": {"content": combined_prompt}}
        payload = (json.dumps(user_event, ensure_ascii=False) + "\n").encode("utf-8")
        proc.stdin.write(payload)
        await proc.stdin.drain()
        proc.stdin.close()
        if hasattr(proc.stdin, "wait_closed"):
            await proc.stdin.wait_closed()

        stderr_task = asyncio.create_task(proc.stderr.read())
        result_envelope: dict[str, Any] | None = None
        last_json_obj: dict[str, Any] | None = None

        while True:
            raw_line = await proc.stdout.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                event_obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event_obj, dict):
                continue
            last_json_obj = event_obj
            event_kind = event_obj.get("event")
            if event_kind == "step_update" and self.progress_callback is not None:
                self.progress_callback(event_obj)
            elif event_kind == "result":
                inner = event_obj.get("result")
                result_envelope = inner if isinstance(inner, dict) else event_obj

        stderr_bytes = await stderr_task
        returncode = await proc.wait()

        if result_envelope is not None:
            return result_envelope
        if last_json_obj is not None and "status" in last_json_obj:
            return last_json_obj

        stderr_text = scrub_secrets(stderr_bytes.decode("utf-8", errors="replace").strip())
        raise BackendError(
            f"agy stream-json exited with code {returncode} without a result envelope. "
            f"stderr={stderr_text[:500]}"
        )

    async def _communicate_print_json(
        self, proc: asyncio.subprocess.Process
    ) -> dict[str, Any]:
        stdout_bytes, stderr_bytes = await proc.communicate()
        stdout_text = stdout_bytes.decode("utf-8", errors="replace").strip()
        stderr_text = scrub_secrets(stderr_bytes.decode("utf-8", errors="replace").strip())

        if not stdout_text:
            raise BackendError(
                f"agy print-json exited with code {proc.returncode} and empty stdout. "
                f"stderr={stderr_text[:500]}"
            )
        try:
            parsed = json.loads(stdout_text)
        except json.JSONDecodeError as exc:
            raise StructuredOutputError(
                f"agy print-json emitted invalid JSON (rc={proc.returncode}): {exc}"
            ) from exc
        if not isinstance(parsed, dict):
            raise StructuredOutputError("agy print-json top-level output was not a JSON object.")
        return parsed

    def _parse_result_envelope(
        self,
        envelope: dict[str, Any],
        wire_model: type[TModel],
        elapsed_seconds: float,
    ) -> tuple[TModel, TokenUsage]:
        status = str(envelope.get("status", "")).upper()
        if status != "SUCCESS":
            raw_err = str(envelope.get("error") or envelope.get("response") or "unknown error")
            raise BackendError(
                scrub_secrets(f"agy returned status={status or 'UNKNOWN'}: {raw_err[:600]}")
            )

        # Plugin-footer immunity: read .structured_output exclusively, never regex-scrape .response.
        structured = envelope.get("structured_output")
        if structured is None:
            raise StructuredOutputError(
                "agy returned status=SUCCESS without 'structured_output'. "
                "Refusing to scrape free-text '.response' to remain immune to plugin footers."
            )

        try:
            validated = wire_model.model_validate(structured)
        except ValidationError as exc:
            raise StructuredOutputError(
                f"agy structured_output failed {wire_model.__name__} validation: {exc}"
            ) from exc

        raw_usage = envelope.get("usage")
        usage_dict = raw_usage if isinstance(raw_usage, dict) else {}
        duration = envelope.get("duration_seconds")
        usage = TokenUsage(
            backend=self.name,
            model=self.resolved_model_label,
            thinking_level=self.config.thinking_level,
            input_tokens=int(usage_dict.get("input_tokens") or 0),
            output_tokens=int(usage_dict.get("output_tokens") or 0),
            thinking_tokens=int(usage_dict.get("thinking_tokens") or 0),
            cache_read_tokens=int(usage_dict.get("cache_read_tokens") or 0),
            duration_seconds=(
                float(duration) if isinstance(duration, int | float) else elapsed_seconds
            ),
        )
        return validated, usage

    async def _terminate_process_group(self, proc: asyncio.subprocess.Process) -> None:
        """POSIX process-group cleanup: SIGINT -> wait -> SIGTERM -> wait -> SIGKILL."""
        if proc.returncode is not None:
            return
        try:
            pgid = os.getpgid(proc.pid)
        except ProcessLookupError:
            return

        for sig, grace in (
            (signal.SIGINT, self.sigint_grace),
            (signal.SIGTERM, self.sigterm_grace),
        ):
            if proc.returncode is not None:
                return
            try:
                os.killpg(pgid, sig)
            except ProcessLookupError:
                return
            try:
                await asyncio.wait_for(proc.wait(), timeout=grace)
                return
            except TimeoutError:
                continue

        if proc.returncode is None:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except ProcessLookupError:
                return
            await proc.wait()

    @staticmethod
    async def _run_quick_cmd(argv: list[str], *, timeout: float) -> tuple[int, str, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return (
                int(proc.returncode or 0),
                stdout_b.decode("utf-8", errors="replace"),
                stderr_b.decode("utf-8", errors="replace"),
            )
        except (OSError, TimeoutError) as exc:
            return (1, "", str(exc))
