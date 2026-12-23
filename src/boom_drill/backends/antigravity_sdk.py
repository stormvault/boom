"""Optional embedded harness driver backed by `google-antigravity>=0.1.24`."""

from __future__ import annotations

import importlib.metadata
import re
import time
from typing import Any, TypeVar

from pydantic import BaseModel

from boom_drill.backends.base import (
    BackendConfig,
    BackendError,
    BackendHealth,
    BackendUnavailableError,
    BackendVersionError,
    BaseNeonBackend,
    StructuredOutputError,
    WireGenerateNodeOutput,
    WireRelationGateOutput,
    WireSeedExpandOutput,
)
from boom_drill.linux.credentials import resolve_gemini_credentials, scrub_secrets
from boom_drill.linux.xdg import state_dir
from boom_drill.models.domain import (
    GenerateNodeRequest,
    GenerateNodeResponse,
    RelationGateRequest,
    RelationGateResponse,
    SeedExpandRequest,
    SeedExpandResponse,
    TokenUsage,
)
from boom_drill.prompts.templates import (
    build_generate_node_prompts,
    build_relation_gate_prompts,
    build_seed_expand_prompts,
)

TModel = TypeVar("TModel", bound=BaseModel)

MIN_SDK_VERSION: tuple[int, int, int] = (0, 1, 24)
MIN_SDK_VERSION_STR = "0.1.24"
NEON_MODEL_ID = "gemini-4-neon"
_NUM_RE = re.compile(r"\d+")


def parse_version_tuple(version_str: str) -> tuple[int, ...]:
    """Parse numeric release components from a PEP 440 version string."""
    parts = [int(m.group(0)) for m in _NUM_RE.finditer(version_str)]
    return tuple(parts[:3]) if parts else (0, 0, 0)


def check_antigravity_sdk_version(*, version_override: str | None = None) -> str:
    """Validate installed `google-antigravity` meets `>=0.1.24` or raise BackendVersionError."""
    if version_override is not None:
        version_str = version_override
    else:
        try:
            version_str = importlib.metadata.version("google-antigravity")
        except importlib.metadata.PackageNotFoundError as exc:
            raise BackendUnavailableError(
                "google-antigravity is not installed. Install `google-antigravity>=0.1.24` "
                "or use `--backend agy` / `--backend genai`."
            ) from exc

    parsed = parse_version_tuple(version_str)
    if parsed < MIN_SDK_VERSION:
        raise BackendVersionError(
            f"google-antigravity {version_str} is unsupported (requires >={MIN_SDK_VERSION_STR}). "
            'Versions <0.1.24 (such as 0.1.22) serialize ThinkingLevel.EXTRA_HIGH as "extra_high" '
            'instead of "xhigh", which the bundled localharness fails to match, and lack '
            "cancellation/subprocess cleanup fixes. Upgrade via "
            "`pip install -U 'google-antigravity>=0.1.24'` or switch to "
            "`--backend agy` or `--backend genai`."
        )
    return version_str


def is_antigravity_sdk_supported(*, version_override: str | None = None) -> bool:
    """Return True iff `google-antigravity>=0.1.24` is installed."""
    try:
        check_antigravity_sdk_version(version_override=version_override)
        return True
    except (BackendUnavailableError, BackendVersionError):
        return False


class AntigravitySdkBackend(BaseNeonBackend):
    """Embedded harness backend guarded strictly to `google-antigravity>=0.1.24`."""

    def __init__(
        self,
        config: BackendConfig | None = None,
        *,
        version_override: str | None = None,
        skip_startup_version_check: bool = False,
    ) -> None:
        self.config = config or BackendConfig(backend="antigravity-sdk")
        self._version_override = version_override
        self._sdk_version: str | None = None
        if not skip_startup_version_check:
            self._sdk_version = check_antigravity_sdk_version(
                version_override=version_override
            )

    @property
    def name(self) -> str:
        return "antigravity-sdk"

    @property
    def model(self) -> str:
        return self.config.model or NEON_MODEL_ID

    async def check_health(self) -> BackendHealth:
        try:
            version = check_antigravity_sdk_version(
                version_override=self._version_override
            )
        except BackendVersionError as exc:
            installed = self._version_override
            if installed is None:
                try:
                    installed = importlib.metadata.version("google-antigravity")
                except importlib.metadata.PackageNotFoundError:
                    installed = None
            return BackendHealth(
                backend=self.name,
                available=False,
                model=self.model,
                thinking_level=self.config.thinking_level,
                version=installed,
                auth_status="version_guard_blocked",
                error=str(exc),
            )
        except BackendUnavailableError as exc:
            return BackendHealth(
                backend=self.name,
                available=False,
                model=self.model,
                thinking_level=self.config.thinking_level,
                auth_status="not_installed",
                error=str(exc),
            )

        if self.config.api_key is not None:
            auth_ok, source = True, "config_api_key"
        elif self.config.use_vertexai:
            auth_ok, source = True, "config_vertexai"
        else:
            creds = resolve_gemini_credentials()
            auth_ok = bool(creds.api_key is not None or creds.use_vertexai)
            source = creds.source

        return BackendHealth(
            backend=self.name,
            available=auth_ok,
            model=self.model,
            thinking_level=self.config.thinking_level,
            version=version,
            auth_status=source if auth_ok else "missing_credentials",
            details={"app_data_dir": str((state_dir() / "ag-sdk").resolve())},
            error=None if auth_ok else "No Gemini API key or Vertex ADC configured.",
        )

    async def expand_seed(self, request: SeedExpandRequest) -> SeedExpandResponse:
        system, user = build_seed_expand_prompts(request)
        parsed, usage = await self._run_agent(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireSeedExpandOutput,
        )
        return parsed.to_response(usage=usage)

    async def evaluate_relation(
        self, request: RelationGateRequest
    ) -> RelationGateResponse:
        system, user = build_relation_gate_prompts(request)
        parsed, usage = await self._run_agent(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireRelationGateOutput,
        )
        return parsed.to_response(usage=usage)

    async def generate_node(
        self, request: GenerateNodeRequest
    ) -> GenerateNodeResponse:
        system, user = build_generate_node_prompts(request)
        parsed, usage = await self._run_agent(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireGenerateNodeOutput,
        )
        return parsed.to_response(usage=usage)

    async def _run_agent(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        wire_model: type[TModel],
    ) -> tuple[TModel, TokenUsage]:
        check_antigravity_sdk_version(version_override=self._version_override)

        try:
            from google.antigravity import (  # type: ignore[import-untyped]
                Agent,
                BuiltinTools,
                GeminiAPIEndpoint,
                GeminiModelOptions,
                LocalAgentConfig,
                ModelTarget,
                VertexEndpoint,
                policy,
            )
            from google.antigravity import (  # type: ignore[import-untyped]
                ThinkingLevel as SdkThinkingLevel,
            )
        except ImportError as exc:
            raise BackendUnavailableError(
                "google-antigravity SDK symbols could not be imported."
            ) from exc

        creds = resolve_gemini_credentials()
        use_vertex = (
            self.config.use_vertexai
            if self.config.use_vertexai is not None
            else creds.use_vertexai
        )
        api_key = (
            self.config.api_key.get_secret_value()
            if self.config.api_key is not None
            else (creds.api_key.get_secret_value() if creds.api_key is not None else None)
        )
        if not use_vertex and not api_key:
            raise BackendUnavailableError(
                "AntigravitySdkBackend requires GEMINI_API_KEY or Vertex ADC credentials."
            )

        sdk_level = {
            "low": SdkThinkingLevel.LOW,
            "medium": SdkThinkingLevel.MEDIUM,
            "high": SdkThinkingLevel.HIGH,
            "xhigh": SdkThinkingLevel.EXTRA_HIGH,
        }[self.config.thinking_level.value]

        options = GeminiModelOptions(
            thinking_level=sdk_level,
            max_output_tokens=self.config.max_output_tokens,
        )
        if use_vertex:
            endpoint: Any = VertexEndpoint(
                project=self.config.vertex_project or creds.project,
                location=self.config.vertex_location or creds.location or "global",
                options=options,
            )
        else:
            endpoint = GeminiAPIEndpoint(api_key=api_key, options=options)

        sdk_app_dir = (state_dir() / "ag-sdk").resolve()
        sdk_app_dir.mkdir(parents=True, exist_ok=True, mode=0o700)

        agent_cfg = LocalAgentConfig(
            model=ModelTarget(name=self.model, endpoint=endpoint),
            system_instruction=system_instruction,
            response_schema=wire_model,
            policies=[policy.deny_all(), policy.allow(BuiltinTools.FINISH.value)],
            app_data_dir=str(sdk_app_dir),
            api_key=api_key,
        )

        t0 = time.monotonic()
        try:
            async with Agent(agent_cfg) as agent:
                response = await agent.run(user_prompt)
                structured = await response.structured_output()
        except Exception as exc:
            raise BackendError(
                scrub_secrets(f"google-antigravity SDK execution failed: {exc}")
            ) from exc
        elapsed = time.monotonic() - t0

        if structured is None:
            raise StructuredOutputError(
                "google-antigravity SDK finished without structured_output."
            )
        validated = (
            structured
            if isinstance(structured, wire_model)
            else wire_model.model_validate(structured)
        )
        usage = TokenUsage(
            backend=self.name,
            model=self.model,
            thinking_level=self.config.thinking_level,
            duration_seconds=elapsed,
        )
        return validated, usage
