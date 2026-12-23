"""NeonBackend protocol, configuration, exception hierarchy, and plugin registry."""

from __future__ import annotations

import importlib.metadata
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, Protocol, Self, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from boom_drill.models.domain import (
    CausalAnchor,
    FollowUpOperator,
    FollowUpSuggestion,
    GeneratedWidgetPayload,
    GenerateNodeRequest,
    GenerateNodeResponse,
    RelationGateRequest,
    RelationGateResponse,
    SeedCandidate,
    SeedExpandRequest,
    SeedExpandResponse,
    ThematicEnvelope,
    ThinkingLevel,
    TokenUsage,
    ValidationReport,
)

# --- Exception Hierarchy ---


class BoomDrillError(Exception):
    """Base exception for the boom-drill framework."""


class BackendError(BoomDrillError):
    """Base error raised by Neon backend drivers."""


class BackendUnavailableError(BackendError):
    """Raised when a requested backend or credentials/binary cannot be found."""


class BackendVersionError(BackendError):
    """Raised when an installed SDK version violates a mandatory compatibility guard."""


class BackendTimeoutError(BackendError):
    """Raised when a backend invocation exceeds its configured timeout."""


class StructuredOutputError(BackendError):
    """Raised when a backend fails to produce schema-valid structured JSON output."""


class ArtifactValidationError(BoomDrillError):
    """Raised when a generated HTML artifact fails static ArtifactValidator checks."""

    def __init__(
        self,
        message: str,
        *,
        report: ValidationReport | None = None,
    ) -> None:
        super().__init__(message)
        self.report = report


class FollowUpCardinalityError(BoomDrillError):
    """Raised when fewer than 2 valid follow-up suggestions survive ranking."""


# --- Wire Schemas for Structured LLM Responses ---


class WireSeedExpandOutput(BaseModel):
    """LLM-facing JSON schema for single-word seed expansion."""

    model_config = ConfigDict(extra="forbid")

    seed_word: str
    candidates: list[SeedCandidate] = Field(min_length=3, max_length=3)

    def to_response(self, usage: TokenUsage | None = None) -> SeedExpandResponse:
        return SeedExpandResponse(
            seed_word=self.seed_word,
            candidates=self.candidates,
            usage=usage,
        )


class WireRelationGateOutput(BaseModel):
    """LLM-facing JSON schema for the 4-factor Relation Gate evaluation."""

    model_config = ConfigDict(extra="forbid")

    causal_continuity: float = Field(ge=0.0, le=1.0)
    mechanistic_framing: float = Field(ge=0.0, le=1.0)
    domain_integrity: float = Field(ge=0.0, le=1.0)
    scope_discipline: float = Field(ge=0.0, le=1.0)
    operator: FollowUpOperator | None = None
    matched_anchor_ids: list[str] = Field(default_factory=list)
    bridge_statement: str = ""
    bridged_prompt: str | None = None
    diagnosis: str = ""
    reformulation_suggestions: list[str] = Field(default_factory=list)

    def to_response(self, usage: TokenUsage | None = None) -> RelationGateResponse:
        return RelationGateResponse(
            causal_continuity=self.causal_continuity,
            mechanistic_framing=self.mechanistic_framing,
            domain_integrity=self.domain_integrity,
            scope_discipline=self.scope_discipline,
            operator=self.operator,
            matched_anchor_ids=self.matched_anchor_ids,
            bridge_statement=self.bridge_statement,
            bridged_prompt=self.bridged_prompt,
            diagnosis=self.diagnosis,
            reformulation_suggestions=self.reformulation_suggestions,
            usage=usage,
        )


class WireGenerateNodeOutput(BaseModel):
    """LLM-facing JSON schema for full node + portable widget generation."""

    model_config = ConfigDict(extra="forbid")

    thematic_envelope: ThematicEnvelope
    answer_markdown: str = Field(min_length=100)
    extracted_anchors: list[CausalAnchor] = Field(min_length=3)
    candidate_followups: list[FollowUpSuggestion] = Field(min_length=2, max_length=5)
    widget: GeneratedWidgetPayload

    def to_response(self, usage: TokenUsage | None = None) -> GenerateNodeResponse:
        return GenerateNodeResponse(
            thematic_envelope=self.thematic_envelope,
            answer_markdown=self.answer_markdown,
            extracted_anchors=self.extracted_anchors,
            candidate_followups=self.candidate_followups,
            widget=self.widget,
            usage=usage,
        )


# --- Backend Configuration & Health ---

ProgressCallback = Callable[[dict[str, Any]], None]


class BackendConfig(BaseModel):
    """Configuration for resolving and instantiating a Gemini 4 Neon backend."""

    model_config = ConfigDict(extra="ignore")

    backend: str = "auto"
    model: str | None = None
    thinking_level: ThinkingLevel = ThinkingLevel.XHIGH
    timeout_seconds: float = Field(default=900.0, gt=0.0)
    max_output_tokens: int = Field(default=65536, ge=1024, le=1_048_576)

    # agy CLI options
    agy_bin: str | None = None
    agy_transport: Literal["stream_json", "print_json"] = "stream_json"
    agy_allow_tools: bool = False

    # google-genai options
    genai_api_mode: Literal["interactions", "generate_content"] = "interactions"
    background_decode: bool = False
    background_poll_interval: float = Field(default=2.0, gt=0.0)
    background_max_poll_interval: float = Field(default=15.0, gt=0.0)

    # Credentials override (optional; otherwise resolved via linux.credentials)
    api_key: SecretStr | None = None
    use_vertexai: bool | None = None
    vertex_project: str | None = None
    vertex_location: str | None = None

    # Replay / offline options
    corpus_dir: Path | None = None
    offline_html: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class BackendHealth(BaseModel):
    """Health and capability report returned by NeonBackend.check_health()."""

    model_config = ConfigDict(extra="forbid")

    backend: str
    available: bool
    model: str | None = None
    thinking_level: ThinkingLevel = ThinkingLevel.XHIGH
    auth_status: str = ""
    version: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


@runtime_checkable
class NeonBackend(Protocol):
    """Async driver protocol for Gemini 4 Neon (XHIGH) backends."""

    @property
    def name(self) -> str: ...

    async def check_health(self) -> BackendHealth: ...

    async def expand_seed(self, request: SeedExpandRequest) -> SeedExpandResponse: ...

    async def evaluate_relation(
        self, request: RelationGateRequest
    ) -> RelationGateResponse: ...

    async def generate_node(
        self, request: GenerateNodeRequest
    ) -> GenerateNodeResponse: ...

    async def aclose(self) -> None: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None: ...


class BaseNeonBackend:
    """Convenience mixin providing default async context manager lifecycle."""

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()


# --- Backend Registry & Auto-Selection ---

BackendFactory = Callable[[BackendConfig], NeonBackend]


def _builtin_agy_factory(config: BackendConfig) -> NeonBackend:
    from boom_drill.backends.agy_cli import AgyCliBackend

    return AgyCliBackend(config=config)


def _builtin_genai_factory(config: BackendConfig) -> NeonBackend:
    from boom_drill.backends.genai_api import GenAIBackend

    return GenAIBackend(config=config)


def _builtin_sdk_factory(config: BackendConfig) -> NeonBackend:
    from boom_drill.backends.antigravity_sdk import AntigravitySdkBackend

    return AntigravitySdkBackend(config=config)


def _builtin_replay_factory(config: BackendConfig) -> NeonBackend:
    from boom_drill.backends.replay import ReplayBackend

    return ReplayBackend(config=config)


def _builtin_mock_factory(config: BackendConfig) -> NeonBackend:
    from boom_drill.backends.mock import MockBackend

    return MockBackend(config=config)


class BackendRegistry:
    """Registry of built-in and entry-point (`boom_drill.backends`) drivers."""

    ENTRY_POINT_GROUP = "boom_drill.backends"

    def __init__(self, *, load_entry_points: bool = True) -> None:
        self._factories: dict[str, BackendFactory] = {
            "agy": _builtin_agy_factory,
            "genai": _builtin_genai_factory,
            "antigravity-sdk": _builtin_sdk_factory,
            "replay": _builtin_replay_factory,
            "mock": _builtin_mock_factory,
        }
        if load_entry_points:
            self._load_entry_points()

    def _load_entry_points(self) -> None:
        try:
            eps = importlib.metadata.entry_points(group=self.ENTRY_POINT_GROUP)
        except Exception:
            return
        for ep in eps:
            if ep.name in self._factories:
                continue

            def _make_loader(entry_point: Any) -> BackendFactory:
                def _factory(cfg: BackendConfig) -> NeonBackend:
                    loaded = entry_point.load()
                    return loaded(cfg) if callable(loaded) else loaded

                return _factory

            self._factories[ep.name] = _make_loader(ep)

    def register(self, name: str, factory: BackendFactory) -> None:
        """Register or override a backend driver factory."""
        key = name.strip().lower()
        if not key or key == "auto":
            raise ValueError(f"Invalid backend name: {name!r}")
        self._factories[key] = factory

    def list_backends(self) -> list[str]:
        """Return sorted names of all registered backends."""
        return sorted(self._factories)

    def create(self, name: str, config: BackendConfig | None = None) -> NeonBackend:
        """Instantiate a backend by name (or auto-select when name == 'auto')."""
        cfg = config or BackendConfig(backend=name)
        key = name.strip().lower()
        if key == "auto":
            return auto_select_backend(cfg, registry=self)
        factory = self._factories.get(key)
        if factory is None:
            available = ", ".join(self.list_backends())
            raise BackendUnavailableError(
                f"Unknown backend {name!r}. Registered backends: {available}."
            )
        return factory(cfg)


def auto_select_backend(
    config: BackendConfig | None = None,
    *,
    registry: BackendRegistry | None = None,
) -> NeonBackend:
    """Resolve the best available Neon backend following documented Linux precedence.

    Precedence:
      1. ``agy`` if binary exists and ``agy login --status`` exits 0.
      2. ``genai`` if ``google-genai`` is importable and API key / Vertex ADC is configured.
      3. ``antigravity-sdk`` if ``google-antigravity>=0.1.24`` is installed and credentials exist.
      4. Otherwise raise ``BackendUnavailableError`` with actionable setup guidance.
    """
    cfg = config or BackendConfig()
    reg = registry or BackendRegistry()

    if cfg.backend and cfg.backend.strip().lower() != "auto":
        return reg.create(cfg.backend, cfg)

    # 1. Local authenticated agy CLI (zero marginal API cost via Google OAuth subscription)
    from boom_drill.backends.agy_cli import find_agy_binary, is_agy_authenticated

    agy_path = find_agy_binary(cfg.agy_bin)
    if agy_path and is_agy_authenticated(agy_path):
        return reg.create("agy", cfg.model_copy(update={"agy_bin": agy_path}))

    # Check direct Gemini API / Vertex ADC credentials once for drivers 2 & 3
    has_creds = bool(cfg.api_key or cfg.use_vertexai)
    if not has_creds:
        try:
            from boom_drill.linux.credentials import resolve_gemini_credentials

            creds = resolve_gemini_credentials()
            has_creds = bool(creds.api_key is not None or creds.use_vertexai)
        except Exception:
            has_creds = False

    # 2. Direct google-genai driver
    if has_creds:
        try:
            import google.genai  # noqa: F401

            return reg.create("genai", cfg)
        except ImportError:
            pass

    # 3. Embedded google-antigravity>=0.1.24 SDK driver
    if has_creds:
        from boom_drill.backends.antigravity_sdk import is_antigravity_sdk_supported

        if is_antigravity_sdk_supported():
            return reg.create("antigravity-sdk", cfg)

    raise BackendUnavailableError(
        "No live Gemini 4 Neon backend is available. Configure one of:\n"
        "  1. Sign in to Antigravity CLI: `agy login` (uses your Antigravity OAuth plan)\n"
        "  2. Set `GEMINI_API_KEY` (or configure keyring / Vertex ADC) for `--backend genai`\n"
        "  3. Use `--backend replay` for deterministic offline corpus exploration"
    )
