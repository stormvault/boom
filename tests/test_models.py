"""Tests for Pydantic v2 domain models and lightweight package exports."""

from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

import boom_drill
from boom_drill.models.domain import (
    AnswerAnatomy,
    ArtifactFlavor,
    CausalAnchor,
    DiagramArtifactMeta,
    DiagramTopology,
    ExplorationEdge,
    ExplorationNode,
    ExplorationSession,
    FollowUpOperator,
    FollowUpSuggestion,
    GeneratedWidgetPayload,
    GenerateNodeResponse,
    InputKind,
    RejectionCode,
    RelationDecisionKind,
    RelationRejection,
    RelationScores,
    SeedCandidate,
    SeedExpansion,
    SessionState,
    ThematicEnvelope,
    ThinkingLevel,
)


def _make_suggestion(idx: int, operator: FollowUpOperator) -> FollowUpSuggestion:
    return FollowUpSuggestion(
        suggestion_id=f"sug_{idx}",
        title=f"Follow-up title {idx}",
        prompt=f"How does interacting factor {idx} modulate the causal pathway?",
        operator=operator,
        anchor_ids=["anchor_1"],
        target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
        rationale="Directly promotes an unmodeled moderator into a second axis.",
        specific_domain_value=0.9,
        causal_anchor_strength=0.85,
        diagram_suitability=0.9,
    )


def _make_node(
    *,
    node_id: str = "aaf30a58e9e55b7c",
    parent_id: str | None = None,
    depth: int = 0,
    input_kind: InputKind = InputKind.ROOT_PROMPT,
    followups: list[FollowUpSuggestion] | None = None,
) -> ExplorationNode:
    if followups is None:
        followups = [
            _make_suggestion(1, FollowUpOperator.MODERATOR_EXPANSION),
            _make_suggestion(2, FollowUpOperator.PHENOTYPE_BIFURCATION),
        ]
    return ExplorationNode(
        node_id=node_id,
        parent_id=parent_id,
        depth=depth,
        input_kind=input_kind,
        raw_user_input="narcissism",
        canonical_prompt="Extrapolate on maternal characteristics shaping adult male narcissism.",
        answer_markdown="Picture a child.\n\n## A\n\n## B\n\n---\n\nExplore below.",
        answer_anatomy=AnswerAnatomy(
            opening_vignette="Picture a child.",
            mechanism_headings=["A", "B"],
            prose_before_diagram="Picture a child.\n\n## A\n\n## B",
            diagram_intro_bridge="Explore below.",
            word_count=12,
        ),
        diagram_meta=DiagramArtifactMeta(
            node_id=node_id,
            filename=f"interactive_visual_im_{node_id}.html",
            artifact_path=f"/tmp/interactive_visual_im_{node_id}.html",
            sha256="a" * 64,
            flavor=ArtifactFlavor.PORTABLE_V1,
            title="Test Diagram",
            topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
            viewbox="0 0 680 468",
            control_labels=["Toggle A", "Toggle B"],
            byte_size=12345,
        ),
        extracted_anchors=[
            CausalAnchor(
                anchor_id="anchor_1",
                label="Overvaluation",
                kind="pathway",
                summary="Inflated reality-detached praise.",
            )
        ],
        followups=followups,
        created_at=datetime.now(UTC),
    )


def test_top_level_package_is_lightweight() -> None:
    assert boom_drill.__version__ == "0.1.0"
    assert boom_drill.ExplorationSession is ExplorationSession
    check_code = (
        "import sys, boom_drill\n"
        "for mod in ('boom_drill.engine', 'boom_drill.backends', "
        "'boom_drill.preview', 'boom_drill.cli'):\n"
        "    assert mod not in sys.modules, f'unexpected eager import: {mod}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", check_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_enum_values_match_contract() -> None:
    assert ThinkingLevel.XHIGH == "xhigh"
    assert InputKind.SINGLE_WORD_SEED == "single_word_seed"
    assert ArtifactFlavor.PORTABLE_V1 == "portable_v1"
    assert ArtifactFlavor.LEGACY_LUMINOUS == "legacy_luminous"
    assert DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE == "feedback_loop_state_machine"
    assert FollowUpOperator.COMPARATIVE_INTERVENTION == "comparative_intervention"
    assert RelationDecisionKind.ACCEPT_BRIDGED == "accept_bridged"
    assert RejectionCode.SURFACE_LEXICAL_DRIFT == "surface_lexical_drift"
    assert SessionState.VALIDATE_AND_PACK_ARTIFACT == "validate_and_pack_artifact"


def test_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        ThematicEnvelope(
            domain="Psychology",
            core_phenomenon="Narcissistic defenses",
            unexpected_field="boom",  # type: ignore[call-arg]
        )


def test_followup_cardinality_enforced_for_non_imported_nodes() -> None:
    # 2 and 3 followups pass
    n2 = _make_node(
        followups=[
            _make_suggestion(1, FollowUpOperator.MODERATOR_EXPANSION),
            _make_suggestion(2, FollowUpOperator.PHENOTYPE_BIFURCATION),
        ]
    )
    assert len(n2.followups) == 2

    n3 = _make_node(
        followups=[
            _make_suggestion(1, FollowUpOperator.MODERATOR_EXPANSION),
            _make_suggestion(2, FollowUpOperator.PHENOTYPE_BIFURCATION),
            _make_suggestion(3, FollowUpOperator.MEDIATOR_MICRO_ZOOM),
        ]
    )
    assert len(n3.followups) == 3

    # 0, 1, and 4 followups fail for non-imported nodes
    for bad_count in (0, 1, 4):
        sugs = [
            _make_suggestion(i + 1, FollowUpOperator.MODERATOR_EXPANSION)
            for i in range(bad_count)
        ]
        with pytest.raises(ValidationError, match="2..3 followups"):
            _make_node(input_kind=InputKind.ROOT_PROMPT, followups=sugs)

    # Imported corpus nodes may have 0 followups
    imported = _make_node(input_kind=InputKind.IMPORTED_CORPUS, followups=[])
    assert imported.followups == []


def test_hex_id_and_filename_validation() -> None:
    with pytest.raises(ValidationError):
        _make_node(node_id="not-a-hex-id")
    with pytest.raises(ValidationError):
        ExplorationEdge(
            source_id="ABCDEF0123456789",  # uppercase invalid
            target_id="0123456789abcdef",
            operator=FollowUpOperator.MODERATOR_EXPANSION,
        )
    with pytest.raises(ValidationError):
        DiagramArtifactMeta(
            node_id="0123456789abcdef",
            filename="wrong_name.html",
            artifact_path="/tmp/wrong.html",
            sha256="0" * 64,
            flavor=ArtifactFlavor.PORTABLE_V1,
            title="Bad",
            topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
            byte_size=10,
        )


def test_seed_expansion_and_rejection_and_widget_constraints() -> None:
    cands = [
        SeedCandidate(
            rank=i,
            domain="Clinical Psychology",
            angle_title=f"Angle {i}",
            canonical_prompt=f"Explain dynamic {i} in developmental attachment pathways.",
            interacting_variables=["maternal style", "paternal buffer"],
            recommended_topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
            rationale="High explanatory density and interactive state space.",
        )
        for i in (1, 2, 3)
    ]
    exp = SeedExpansion(seed_word="narcissism", candidates=cands, selected_rank=1)
    assert len(exp.candidates) == 3

    with pytest.raises(ValidationError):
        SeedExpansion(seed_word="narcissism", candidates=cands[:2])

    scores = RelationScores(
        causal_continuity=0.1,
        mechanistic_framing=0.7,
        domain_integrity=0.1,
        scope_discipline=0.8,
        composite=0.35,
        failed_floors=["domain_integrity", "causal_continuity"],
    )
    rej = RelationRejection(
        rejection_code=RejectionCode.DOMAIN_JUMP,
        scores=scores,
        diagnosis="Leaves psychology domain entirely for systems programming.",
        reformulation_suggestions=[
            "Ask about paternal buffering against maternal enmeshment.",
            "Start a fresh drill session via `boom drill` for Linux namespaces.",
        ],
    )
    assert len(rej.reformulation_suggestions) == 2

    with pytest.raises(ValidationError):
        RelationRejection(
            rejection_code=RejectionCode.DOMAIN_JUMP,
            scores=scores,
            diagnosis="Only one suggestion is forbidden by contract.",
            reformulation_suggestions=["Single suggestion"],
        )

    widget = GeneratedWidgetPayload(
        title="Causal Flow",
        topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
        viewbox="0 0 680 468",
        widget_css=".card { padding: 12px; }",
        widget_html='<div class="widget-container"><svg viewBox="0 0 680 468"></svg></div>',
        widget_js="window.pageVault.save('viz.state', {});",
        control_labels=["A", "B"],
    )
    assert widget.viewbox == "0 0 680 468"

    with pytest.raises(ValidationError):
        GeneratedWidgetPayload(
            title="Bad ViewBox",
            topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
            viewbox="0 0 680.5 468",
            widget_css="",
            widget_html="",
            widget_js="",
            control_labels=["A", "B"],
        )

    resp = GenerateNodeResponse(
        thematic_envelope=ThematicEnvelope(domain="Psychology", core_phenomenon="Narcissism"),
        answer_markdown="X" * 120,
        extracted_anchors=[
            CausalAnchor(anchor_id=f"a{i}", label=f"L{i}", kind="pathway", summary="Summary text")
            for i in range(3)
        ],
        candidate_followups=[
            _make_suggestion(1, FollowUpOperator.MODERATOR_EXPANSION),
            _make_suggestion(2, FollowUpOperator.PHENOTYPE_BIFURCATION),
        ],
        widget=widget,
    )
    assert resp.fixed_node_id is None


def test_session_json_roundtrip() -> None:
    now = datetime.now(UTC)
    root = _make_node(node_id="aaf30a58e9e55b7c", parent_id=None, depth=0)
    child = _make_node(
        node_id="c6a462a14546fbbd",
        parent_id="aaf30a58e9e55b7c",
        depth=1,
        input_kind=InputKind.SUGGESTED_FOLLOWUP,
    )
    edge = ExplorationEdge(
        source_id=root.node_id,
        target_id=child.node_id,
        operator=FollowUpOperator.MODERATOR_EXPANSION,
        matched_anchor_ids=["anchor_1"],
        bridge_statement="Adds paternal stance as second axis.",
        coherence_score=1.0,
    )
    session = ExplorationSession(
        session_id="0123456789abcdef",
        thematic_envelope=ThematicEnvelope(
            domain="Developmental Psychology",
            core_phenomenon="Male Narcissism",
            key_constructs=["overvaluation", "enmeshment"],
            seed_word="narcissism",
        ),
        root_node_id=root.node_id,
        cursor_node_id=child.node_id,
        state=SessionState.AWAIT_NEXT_ACTION,
        nodes={root.node_id: root, child.node_id: child},
        edges=[edge],
        created_at=now,
        updated_at=now,
    )
    raw = session.model_dump_json()
    restored = ExplorationSession.model_validate_json(raw)
    assert restored == session
