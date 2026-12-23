"""Direct Gemini Developer / Vertex AI driver via `google-genai` for Gemini 4 Neon."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import time
import warnings
from collections.abc import Mapping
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
from boom_drill.linux.credentials import resolve_gemini_credentials, scrub_secrets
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

NEON_MODEL_ID = "gemini-4-neon"
DEFAULT_HTTP_TIMEOUT_MS = 900_000  # 15 minutes in milliseconds (google-genai HttpOptions)
FORBIDDEN_NEON_PARAMS: frozenset[str] = frozenset(
    {"temperature", "top_p", "top_k", "thinking_budget", "cached_content"}
)
_INTERACTION_RUNNING_STATUSES = frozenset({"in_progress", "running", "queued", "pending"})
_INTERACTION_FAILED_STATUSES = frozenset({"failed", "cancelled", "canceled", "error"})


def assert_neon_payload_clean(payload: Mapping[str, Any]) -> None:
    """Guard against parameters forbidden or rejected by Gemini 4 Neon."""

    def _walk(obj: Any, path: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                key_str = str(key)
                if key_str in FORBIDDEN_NEON_PARAMS and value is not None:
                    loc = path or "root"
                    raise BackendError(
                        f"Forbidden Gemini 4 Neon parameter {key_str!r} detected at {loc}."
                    )
                if key_str == "thinking_level" and str(value).lower() == "minimal":
                    raise BackendError(
                        "Gemini 4 Neon rejects thinking_level='minimal'; use low/medium/high/xhigh."
                    )
                _walk(value, f"{path}.{key_str}" if path else key_str)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}[{idx}]")

    _walk(payload)


def _extract_attr(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, Mapping) and name in obj:
            val = obj[name]
            if val is not None:
                return val
        elif hasattr(obj, name):
            val = getattr(obj, name)
            if val is not None:
                return val
    return default


def _extract_interaction_text(interaction: Any) -> str:
    """Extract structured JSON text from a google-genai Interactions API response."""
    direct = _extract_attr(interaction, "output_text", "text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    outputs = _extract_attr(interaction, "outputs", default=[])
    if isinstance(outputs, list):
        chunks: list[str] = []
        for item in outputs:
            item_type = str(_extract_attr(item, "type", default="")).lower()
            if item_type == "thought":
                continue
            text = _extract_attr(item, "text", "content")
            if isinstance(text, str) and text.strip():
                chunks.append(text.strip())
            elif isinstance(text, dict):
                chunks.append(json.dumps(text))
        if chunks:
            return chunks[-1]

    raise StructuredOutputError(
        "Interactions API returned no structured text output from Gemini 4 Neon."
    )


def _extract_usage_from_obj(
    usage_obj: Any,
    *,
    backend: str,
    model: str,
    thinking_level: ThinkingLevel,
    duration_seconds: float,
) -> TokenUsage:
    if usage_obj is None:
        return TokenUsage(
            backend=backend,
            model=model,
            thinking_level=thinking_level,
            duration_seconds=duration_seconds,
        )
    return TokenUsage(
        backend=backend,
        model=model,
        thinking_level=thinking_level,
        input_tokens=int(
            _extract_attr(
                usage_obj,
                "total_input_tokens",
                "input_tokens",
                "prompt_token_count",
                default=0,
            )
            or 0
        ),
        output_tokens=int(
            _extract_attr(
                usage_obj,
                "total_output_tokens",
                "output_tokens",
                "candidates_token_count",
                default=0,
            )
            or 0
        ),
        thinking_tokens=int(
            _extract_attr(
                usage_obj,
                "total_thought_tokens",
                "thinking_tokens",
                "thoughts_token_count",
                default=0,
            )
            or 0
        ),
        cache_read_tokens=int(
            _extract_attr(
                usage_obj,
                "total_cached_tokens",
                "cache_read_tokens",
                "cached_content_token_count",
                default=0,
            )
            or 0
        ),
        duration_seconds=duration_seconds,
    )


class GenAIBackend(BaseNeonBackend):
    """Direct Gemini 4 Neon (`XHIGH`) backend using `google-genai`."""

    def __init__(
        self,
        config: BackendConfig | None = None,
        *,
        client: Any | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> None:
        self.config = config or BackendConfig(backend="genai")
        if str(self.config.thinking_level).lower() == "minimal":
            raise BackendError(
                "Gemini 4 Neon does not support thinking_level='minimal'; "
                "use low, medium, high, or xhigh."
            )
        self._client = client
        self.progress_callback = progress_callback

    @property
    def name(self) -> str:
        return "genai"

    @property
    def model(self) -> str:
        return self.config.model or NEON_MODEL_ID

    @property
    def http_timeout_ms(self) -> int:
        return max(1_000, int(self.config.timeout_seconds * 1000))

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise BackendUnavailableError(
                "google-genai is not installed. Install via `pip install 'boom-drill[genai]'`."
            ) from exc

        http_options = types.HttpOptions(timeout=self.http_timeout_ms)

        if self.config.use_vertexai:
            self._client = genai.Client(
                vertexai=True,
                project=self.config.vertex_project,
                location=self.config.vertex_location,
                http_options=http_options,
            )
            return self._client

        if self.config.api_key is not None:
            self._client = genai.Client(
                api_key=self.config.api_key.get_secret_value(),
                http_options=http_options,
            )
            return self._client

        creds = resolve_gemini_credentials()
        if creds.use_vertexai:
            self._client = genai.Client(
                vertexai=True,
                project=creds.project,
                location=creds.location,
                http_options=http_options,
            )
            return self._client
        if creds.api_key is not None:
            self._client = genai.Client(
                api_key=creds.api_key.get_secret_value(),
                http_options=http_options,
            )
            return self._client

        raise BackendUnavailableError(
            "No Gemini API key or Vertex AI ADC credentials found for GenAIBackend. "
            "Set GEMINI_API_KEY, configure keyring, or use `--backend agy` / `--backend replay`."
        )

    async def check_health(self) -> BackendHealth:
        try:
            version = importlib.metadata.version("google-genai")
        except importlib.metadata.PackageNotFoundError:
            return BackendHealth(
                backend=self.name,
                available=False,
                model=self.model,
                thinking_level=self.config.thinking_level,
                error="google-genai package is not installed.",
            )

        native_xhigh = False
        try:
            from google.genai import types

            native_xhigh = getattr(types.ThinkingLevel, "XHIGH", None) is not None
        except ImportError:
            pass

        if self.config.api_key is not None:
            auth_ok, auth_source = True, "config_api_key"
        elif self.config.use_vertexai:
            auth_ok, auth_source = True, "config_vertexai"
        else:
            creds = resolve_gemini_credentials()
            auth_ok = bool(creds.api_key is not None or creds.use_vertexai)
            auth_source = creds.source

        details: dict[str, Any] = {
            "api_mode": self.config.genai_api_mode,
            "http_timeout_ms": self.http_timeout_ms,
            "native_xhigh_enum": native_xhigh,
            "background_decode": self.config.background_decode,
        }
        if not native_xhigh:
            details["upgrade_hint"] = (
                "Installed google-genai lacks native ThinkingLevel.XHIGH; Interactions API "
                "uses {'thinking_level': 'xhigh'} cleanly, or upgrade to google-genai>=3.12.0."
            )

        return BackendHealth(
            backend=self.name,
            available=auth_ok,
            model=self.model,
            thinking_level=self.config.thinking_level,
            auth_status=auth_source if auth_ok else "missing_credentials",
            version=version,
            details=details,
            error=None if auth_ok else "No GEMINI_API_KEY, keyring secret, or Vertex ADC found.",
        )

    async def expand_seed(self, request: SeedExpandRequest) -> SeedExpandResponse:
        system, user = build_seed_expand_prompts(request)
        parsed, usage = await self._dispatch_structured(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireSeedExpandOutput,
        )
        return parsed.to_response(usage=usage)

    async def evaluate_relation(
        self, request: RelationGateRequest
    ) -> RelationGateResponse:
        system, user = build_relation_gate_prompts(request)
        parsed, usage = await self._dispatch_structured(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireRelationGateOutput,
        )
        return parsed.to_response(usage=usage)

    async def generate_node(
        self, request: GenerateNodeRequest
    ) -> GenerateNodeResponse:
        system, user = build_generate_node_prompts(request)
        parsed, usage = await self._dispatch_structured(
            system_instruction=system,
            user_prompt=user,
            wire_model=WireGenerateNodeOutput,
        )
        return parsed.to_response(usage=usage)

    async def _dispatch_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        wire_model: type[TModel],
    ) -> tuple[TModel, TokenUsage]:
        if self.config.genai_api_mode == "generate_content":
            return await self._call_generate_content(
                system_instruction=system_instruction,
                user_prompt=user_prompt,
                wire_model=wire_model,
            )
        return await self._call_interactions(
            system_instruction=system_instruction,
            user_prompt=user_prompt,
            wire_model=wire_model,
        )

    async def _call_interactions(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        wire_model: type[TModel],
    ) -> tuple[TModel, TokenUsage]:
        client = self._get_client()
        schema_dict = wire_model.model_json_schema()

        generation_config: dict[str, Any] = {
            "thinking_level": self.config.thinking_level.value,
            "thinking_summaries": "auto",
            "max_output_tokens": self.config.max_output_tokens,
        }
        create_kwargs: dict[str, Any] = {
            "model": self.model,
            "input": user_prompt,
            "system_instruction": system_instruction,
            "response_format": schema_dict,
            "generation_config": generation_config,
        }
        if self.config.background_decode:
            create_kwargs["background"] = True

        assert_neon_payload_clean(create_kwargs)

        t0 = time.monotonic()
        try:
            interaction = await asyncio.to_thread(
                client.interactions.create, **create_kwargs
            )
        except Exception as exc:
            raise BackendError(
                scrub_secrets(f"Gemini Interactions API error: {exc}")
            ) from exc

        status = str(_extract_attr(interaction, "status", default="completed")).lower()
        poll_interval = self.config.background_poll_interval

        while status in _INTERACTION_RUNNING_STATUSES:
            elapsed = time.monotonic() - t0
            if elapsed >= self.config.timeout_seconds:
                raise BackendTimeoutError(
                    f"Gemini background interaction timed out after {elapsed:.1f}s."
                )
            interaction_id = _extract_attr(interaction, "id")
            if not interaction_id:
                raise BackendError(
                    "Background interaction reported running status without an interaction id."
                )
            if self.progress_callback is not None:
                self.progress_callback(
                    {
                        "event": "interaction_poll",
                        "interaction_id": interaction_id,
                        "status": status,
                        "elapsed_seconds": round(elapsed, 2),
                    }
                )
            await asyncio.sleep(poll_interval)
            poll_interval = min(
                self.config.background_max_poll_interval, poll_interval * 1.5
            )
            try:
                interaction = await asyncio.to_thread(
                    client.interactions.get, id=interaction_id
                )
            except Exception as exc:
                raise BackendError(
                    scrub_secrets(f"Failed polling Gemini interaction {interaction_id}: {exc}")
                ) from exc
            status = str(_extract_attr(interaction, "status", default="completed")).lower()

        elapsed = time.monotonic() - t0
        if status in _INTERACTION_FAILED_STATUSES:
            err_detail = _extract_attr(interaction, "error", default="unknown error")
            raise BackendError(
                scrub_secrets(f"Gemini interaction ended with status={status}: {err_detail}")
            )

        raw_text = _extract_interaction_text(interaction)
        validated = self._validate_json_text(raw_text, wire_model)
        usage = _extract_usage_from_obj(
            _extract_attr(interaction, "usage", "usage_metadata"),
            backend=self.name,
            model=self.model,
            thinking_level=self.config.thinking_level,
            duration_seconds=elapsed,
        )
        return validated, usage

    async def _call_generate_content(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        wire_model: type[TModel],
    ) -> tuple[TModel, TokenUsage]:
        client = self._get_client()
        try:
            from google.genai import types
        except ImportError as exc:
            raise BackendUnavailableError("google-genai is not installed.") from exc

        schema_dict = wire_model.model_json_schema()
        thinking_cfg = self._build_thinking_config(types)

        # Explicitly omit temperature, top_p, top_k, thinking_budget, cached_content.
        gen_cfg = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_json_schema=schema_dict,
            max_output_tokens=self.config.max_output_tokens,
            thinking_config=thinking_cfg,
        )

        # Sanity-check dumped config for zero forbidden Neon parameters.
        dumped = gen_cfg.model_dump(exclude_none=True) if hasattr(gen_cfg, "model_dump") else {}
        if isinstance(dumped, Mapping):
            assert_neon_payload_clean(dumped)

        t0 = time.monotonic()
        try:
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=self.model,
                contents=user_prompt,
                config=gen_cfg,
            )
        except Exception as exc:
            raise BackendError(
                scrub_secrets(f"Gemini generate_content error: {exc}")
            ) from exc
        elapsed = time.monotonic() - t0

        raw_text = _extract_attr(response, "text")
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise StructuredOutputError("Gemini generate_content returned empty text response.")

        validated = self._validate_json_text(raw_text, wire_model)
        usage = _extract_usage_from_obj(
            _extract_attr(response, "usage_metadata", "usage"),
            backend=self.name,
            model=self.model,
            thinking_level=self.config.thinking_level,
            duration_seconds=elapsed,
        )
        return validated, usage

    def _build_thinking_config(self, types_module: Any) -> Any:
        """Version-aware ThinkingConfig supporting both google-genai 2.34.0 and >=3.12.0."""
        level_upper = self.config.thinking_level.value.upper()
        native_member = getattr(types_module.ThinkingLevel, level_upper, None)
        if native_member is not None:
            return types_module.ThinkingConfig(
                thinking_level=native_member,
                include_thoughts=True,
            )

        # google-genai 2.34.0 CaseInSensitiveEnum fallback for "XHIGH"
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r".*XHIGH is not a valid ThinkingLevel.*",
                category=UserWarning,
            )
            return types_module.ThinkingConfig(
                thinking_level=level_upper,
                include_thoughts=True,
            )

    @staticmethod
    def _validate_json_text(raw_text: str, wire_model: type[TModel]) -> TModel:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 3 and lines[-1].strip().startswith("```"):
                cleaned = "\n".join(lines[1:-1]).strip()
        try:
            return wire_model.model_validate_json(cleaned)
        except ValidationError as exc:
            raise StructuredOutputError(
                f"Gemini JSON output failed {wire_model.__name__} validation: {exc}"
            ) from exc
