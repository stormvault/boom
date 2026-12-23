"""Core Pydantic v2 domain models and cross-slice I/O contracts for boom-drill."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ThinkingLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"


class InputKind(StrEnum):
    SINGLE_WORD_SEED = "single_word_seed"
    ROOT_PROMPT = "root_prompt"
    SUGGESTED_FOLLOWUP = "suggested_followup"
    CUSTOM_FOLLOWUP = "custom_followup"
    IMPORTED_CORPUS = "imported_corpus"


class ArtifactFlavor(StrEnum):
    PORTABLE_V1 = "portable_v1"
    LEGACY_LUMINOUS = "legacy_luminous"


class DiagramTopology(StrEnum):
    WEIGHTED_CAUSAL_DAG = "weighted_causal_dag"
    SYSTEMIC_INTERACTION_TRIAD = "systemic_interaction_triad"
    DUAL_BRANCH_BIFURCATION = "dual_branch_bifurcation"
    FEEDBACK_LOOP_STATE_MACHINE = "feedback_loop_state_machine"


class FollowUpOperator(StrEnum):
    MODERATOR_EXPANSION = "moderator_expansion"
    PHENOTYPE_BIFURCATION = "phenotype_bifurcation"
    MEDIATOR_MICRO_ZOOM = "mediator_micro_zoom"
    COMPARATIVE_INTERVENTION = "comparative_intervention"


class RelationDecisionKind(StrEnum):
    ACCEPT_DIRECT = "accept_direct"
    ACCEPT_BRIDGED = "accept_bridged"
    REJECT = "reject"


class RejectionCode(StrEnum):
    INVALID_INPUT = "invalid_input"
    DUPLICATE_OF_ANCESTOR = "duplicate_of_ancestor"
    DOMAIN_JUMP = "domain_jump"
    SURFACE_LEXICAL_DRIFT = "surface_lexical_drift"
    NON_MECHANISTIC_OR_TRIVIA = "non_mechanistic_or_trivia"
    SCOPE_EXPLOSION = "scope_explosion"
    WEAK_RELATION = "weak_relation"


class SessionState(StrEnum):
    IDLE = "idle"
    INGEST_INPUT = "ingest_input"
    EXPAND_SINGLE_WORD_SEED = "expand_single_word_seed"
    EVALUATE_RELATION_GATE = "evaluate_relation_gate"
    SYNTHESIZE_BRIDGE = "synthesize_bridge"
    REJECTION_FEEDBACK = "rejection_feedback"
    GENERATE_ARTIFACT = "generate_artifact"
    VALIDATE_AND_PACK_ARTIFACT = "validate_and_pack_artifact"
    PRESENT_AND_PREVIEW = "present_and_preview"
    AWAIT_NEXT_ACTION = "await_next_action"
    BACKTRACK_CURSOR = "backtrack_cursor"
    TERMINATED = "terminated"


class CausalAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anchor_id: str = Field(min_length=2, max_length=80)
    label: str = Field(min_length=2)
    kind: Literal[
        "pathway",
        "mediator",
        "outcome",
        "moderator",
        "caveat",
        "arena",
        "mechanism",
    ]
    summary: str = Field(min_length=4)


class SeedCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rank: int = Field(ge=1, le=3)
    domain: str = Field(min_length=2)
    angle_title: str = Field(min_length=3)
    canonical_prompt: str = Field(min_length=12)
    interacting_variables: list[str] = Field(min_length=2, max_length=8)
    recommended_topology: DiagramTopology
    rationale: str = Field(min_length=10)


class SeedExpansion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_word: str
    candidates: list[SeedCandidate] = Field(min_length=3, max_length=3)
    selected_rank: int | None = Field(default=None, ge=1, le=3)
    custom_override: str | None = None


class AnswerAnatomy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opening_vignette: str
    mechanism_headings: list[str] = Field(default_factory=list)
    prose_before_diagram: str
    diagram_intro_bridge: str = ""
    guided_interaction_callout: str = ""
    bold_ui_labels: list[str] = Field(default_factory=list)
    word_count: int = Field(ge=0)


class DiagramArtifactMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    filename: str = Field(pattern=r"^interactive_visual_im_[0-9a-f]{16}\.html$")
    artifact_path: str
    sha256: str
    flavor: ArtifactFlavor
    title: str
    topology: DiagramTopology
    viewbox: str | None = None
    control_labels: list[str] = Field(default_factory=list)
    state_key: str = "viz.state"
    byte_size: int = Field(ge=0)


class FollowUpSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suggestion_id: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=3)
    prompt: str = Field(min_length=12)
    operator: FollowUpOperator
    anchor_ids: list[str] = Field(min_length=1)
    target_topology: DiagramTopology
    rationale: str = Field(min_length=8)
    specific_domain_value: float = Field(ge=0.0, le=1.0)
    causal_anchor_strength: float = Field(ge=0.0, le=1.0)
    diagram_suitability: float = Field(ge=0.0, le=1.0)
    novelty_vs_visited: float = Field(default=1.0, ge=0.0, le=1.0)
    composite_score: float = Field(default=0.0, ge=0.0, le=1.0)


class RelationScores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    causal_continuity: float = Field(ge=0.0, le=1.0)
    mechanistic_framing: float = Field(ge=0.0, le=1.0)
    domain_integrity: float = Field(ge=0.0, le=1.0)
    scope_discipline: float = Field(ge=0.0, le=1.0)
    composite: float = Field(ge=0.0, le=1.0)
    failed_floors: list[str] = Field(default_factory=list)


class RelationRejection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rejection_code: RejectionCode
    scores: RelationScores
    diagnosis: str = Field(min_length=10)
    reformulation_suggestions: list[str] = Field(min_length=2, max_length=3)


class RelationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: RelationDecisionKind
    scores: RelationScores
    operator: FollowUpOperator | None = None
    matched_anchor_ids: list[str] = Field(default_factory=list)
    bridge_statement: str | None = None
    bridged_prompt: str | None = None
    rejection: RelationRejection | None = None


class RejectedAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_prompt: str
    parent_node_id: str
    rejection: RelationRejection
    timestamp: datetime


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backend: str
    model: str
    thinking_level: ThinkingLevel = ThinkingLevel.XHIGH
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    cache_read_tokens: int = 0
    duration_seconds: float = 0.0


class ThematicEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str
    core_phenomenon: str
    key_constructs: list[str] = Field(default_factory=list)
    seed_word: str | None = None


class ExplorationEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    target_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    operator: FollowUpOperator
    matched_anchor_ids: list[str] = Field(default_factory=list)
    bridge_statement: str = ""
    coherence_score: float | None = Field(default=None, ge=0.0, le=1.0)


class ExplorationNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    parent_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    depth: int = Field(ge=0)
    input_kind: InputKind
    raw_user_input: str
    canonical_prompt: str
    seed_expansion: SeedExpansion | None = None
    relation_decision: RelationDecision | None = None
    answer_markdown: str
    answer_anatomy: AnswerAnatomy
    diagram_meta: DiagramArtifactMeta
    extracted_anchors: list[CausalAnchor] = Field(default_factory=list)
    followups: list[FollowUpSuggestion] = Field(default_factory=list)
    rejected_attempts: list[RejectedAttempt] = Field(default_factory=list)
    usage: TokenUsage | None = None
    created_at: datetime

    @model_validator(mode="after")
    def _enforce_followup_cardinality(self) -> ExplorationNode:
        if self.input_kind != InputKind.IMPORTED_CORPUS and not (2 <= len(self.followups) <= 3):
            raise ValueError(
                f"Non-imported node must have 2..3 followups, got {len(self.followups)}"
            )
        return self


class ExplorationSession(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    session_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    thematic_envelope: ThematicEnvelope | None = None
    root_node_id: str | None = None
    cursor_node_id: str | None = None
    state: SessionState = SessionState.IDLE
    nodes: dict[str, ExplorationNode] = Field(default_factory=dict)
    edges: list[ExplorationEdge] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check_id: str
    severity: Literal["error", "warning", "info"]
    message: str


class ValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_path: str | None = None
    flavor: ArtifactFlavor
    passed: bool
    issues: list[ValidationIssue] = Field(default_factory=list)


class ParsedArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    filename: str
    source_path: str | None = None
    flavor: ArtifactFlavor
    prompt: str
    answer_markdown: str
    answer_anatomy: AnswerAnatomy
    title: str
    topology: DiagramTopology
    viewbox: str | None = None
    control_labels: list[str] = Field(default_factory=list)
    html_body_after_comments: str
    sha256: str
    byte_size: int


# --- Backend Structured I/O Contracts ---


class SeedExpandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_word: str
    domain_hint: str | None = None


class SeedExpandResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_word: str
    candidates: list[SeedCandidate] = Field(min_length=3, max_length=3)
    usage: TokenUsage | None = None


class AncestorSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    depth: int
    canonical_prompt: str
    title: str
    key_anchors: list[CausalAnchor]


class RelationGateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_prompt: str
    thematic_envelope: ThematicEnvelope
    ancestors: list[AncestorSummary] = Field(min_length=1)


class RelationGateResponse(BaseModel):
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
    usage: TokenUsage | None = None


class GeneratedWidgetPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3)
    topology: DiagramTopology
    viewbox: str = Field(pattern=r"^0\s+0\s+\d+\s+\d+$")
    widget_css: str
    widget_html: str
    widget_js: str
    control_labels: list[str] = Field(min_length=2)


class GenerateNodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_prompt: str
    thematic_envelope: ThematicEnvelope | None = None
    ancestors: list[AncestorSummary] = Field(default_factory=list)
    visited_prompts: list[str] = Field(default_factory=list)
    bridge_statement: str | None = None
    preferred_topology: DiagramTopology | None = None
    repair_feedback: list[ValidationIssue] = Field(default_factory=list)
    offline_html: bool = False


class GenerateNodeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thematic_envelope: ThematicEnvelope
    answer_markdown: str = Field(min_length=100)
    extracted_anchors: list[CausalAnchor] = Field(min_length=3)
    candidate_followups: list[FollowUpSuggestion] = Field(min_length=2, max_length=5)
    widget: GeneratedWidgetPayload | None = None
    raw_legacy_html: str | None = None
    fixed_node_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    usage: TokenUsage | None = None


__all__ = [
    "AncestorSummary",
    "AnswerAnatomy",
    "ArtifactFlavor",
    "CausalAnchor",
    "DiagramArtifactMeta",
    "DiagramTopology",
    "ExplorationEdge",
    "ExplorationNode",
    "ExplorationSession",
    "FollowUpOperator",
    "FollowUpSuggestion",
    "GenerateNodeRequest",
    "GenerateNodeResponse",
    "GeneratedWidgetPayload",
    "InputKind",
    "ParsedArtifact",
    "RejectedAttempt",
    "RejectionCode",
    "RelationDecision",
    "RelationDecisionKind",
    "RelationGateRequest",
    "RelationGateResponse",
    "RelationRejection",
    "RelationScores",
    "SeedCandidate",
    "SeedExpandRequest",
    "SeedExpandResponse",
    "SeedExpansion",
    "SessionState",
    "ThematicEnvelope",
    "ThinkingLevel",
    "TokenUsage",
    "ValidationIssue",
    "ValidationReport",
]
