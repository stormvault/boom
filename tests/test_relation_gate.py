"""Tests for Hybrid RelationGate (Stage 0 guards, Stage 1 veto floors, and 8-row matrix)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from boom_drill.backends.mock import MockBackend
from boom_drill.backends.replay import (
    BIFURCATION_ID,
    FATHER_TRIAD_ID,
    PSYCHOLOGY_ENVELOPE,
    ROOT_CORPUS_ID,
    ReplayBackend,
    psychology_anchors_for_node,
)
from boom_drill.engine.relation_gate import RelationGate
from boom_drill.models.domain import (
    AnswerAnatomy,
    ArtifactFlavor,
    DiagramArtifactMeta,
    DiagramTopology,
    ExplorationEdge,
    ExplorationNode,
    ExplorationSession,
    FollowUpOperator,
    InputKind,
    RejectionCode,
    RelationDecisionKind,
    RelationGateResponse,
    SessionState,
)
from boom_drill.session.graph import add_node_to_session

PSYCHOLOGY_DIR = Path("/home/self/git/boom/psychology")


def _build_psychology_session(cursor_id: str = ROOT_CORPUS_ID) -> ExplorationSession:
    now = datetime.now(UTC)
    session = ExplorationSession(
        session_id="1111222233334444",
        thematic_envelope=PSYCHOLOGY_ENVELOPE,
        state=SessionState.AWAIT_NEXT_ACTION,
        created_at=now,
        updated_at=now,
    )

    specs = [
        (
            ROOT_CORPUS_ID,
            None,
            0,
            "Extrapolate on the potential and/or known reasons narcissism is developed in men "
            "because of their mothers' characteristics.",
            "Maternal Relational Patterns to Adult Male Narcissistic Presentations",
            DiagramTopology.WEIGHTED_CAUSAL_DAG,
        ),
        (
            FATHER_TRIAD_ID,
            ROOT_CORPUS_ID,
            1,
            "How does a father's presence, absence, passivity, or own narcissism interact with "
            "maternal parenting styles in shaping narcissism in sons?",
            "Family-Triad System Simulator",
            DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
        ),
        (
            BIFURCATION_ID,
            ROOT_CORPUS_ID,
            1,
            "Compare how grandiose narcissism and vulnerable (covert) narcissism show up "
            "differently in men's romantic and workplace relationships.",
            "Narcissistic Ego Threat Bifurcation Diagram",
            DiagramTopology.DUAL_BRANCH_BIFURCATION,
        ),
    ]

    for nid, parent_id, depth, prompt, title, topology in specs:
        node = ExplorationNode(
            node_id=nid,
            parent_id=parent_id,
            depth=depth,
            input_kind=InputKind.IMPORTED_CORPUS,
            raw_user_input=prompt,
            canonical_prompt=prompt,
            answer_markdown="Placeholder imported answer body for gate testing.",
            answer_anatomy=AnswerAnatomy(
                opening_vignette="Picture a scene.",
                prose_before_diagram="Prose.",
                word_count=10,
            ),
            diagram_meta=DiagramArtifactMeta(
                node_id=nid,
                filename=f"interactive_visual_im_{nid}.html",
                artifact_path=str(PSYCHOLOGY_DIR / f"interactive_visual_im_{nid}.html"),
                sha256="0" * 64,
                flavor=ArtifactFlavor.LEGACY_LUMINOUS,
                title=title,
                topology=topology,
                byte_size=1000,
            ),
            extracted_anchors=psychology_anchors_for_node(nid),
            followups=[],
            created_at=now,
        )
        edge = (
            ExplorationEdge(
                source_id=parent_id,
                target_id=nid,
                operator=(
                    FollowUpOperator.MODERATOR_EXPANSION
                    if nid == FATHER_TRIAD_ID
                    else FollowUpOperator.PHENOTYPE_BIFURCATION
                ),
            )
            if parent_id is not None
            else None
        )
        add_node_to_session(session, node, edge=edge)

    session.cursor_node_id = cursor_id
    return session


def test_stage0_rejects_empty_and_short_inputs_without_calling_backend() -> None:
    gate = RelationGate()
    backend = MockBackend()
    session = _build_psychology_session(ROOT_CORPUS_ID)

    for bad in ("", "   ", "??!", "ab"):
        decision = asyncio.run(gate.evaluate(backend, session, bad))
        assert decision.decision == RelationDecisionKind.REJECT
        assert decision.rejection is not None
        assert decision.rejection.rejection_code == RejectionCode.INVALID_INPUT
        assert 2 <= len(decision.rejection.reformulation_suggestions) <= 3

    assert len(backend.relation_calls) == 0


def test_stage0_rejects_duplicate_ancestor_without_calling_backend() -> None:
    gate = RelationGate()
    backend = MockBackend()
    session = _build_psychology_session(FATHER_TRIAD_ID)

    root_prompt = session.nodes[ROOT_CORPUS_ID].canonical_prompt
    decision = asyncio.run(gate.evaluate(backend, session, root_prompt))
    assert decision.decision == RelationDecisionKind.REJECT
    assert decision.rejection is not None
    assert decision.rejection.rejection_code == RejectionCode.DUPLICATE_OF_ANCESTOR
    assert ROOT_CORPUS_ID in decision.rejection.diagnosis
    assert 2 <= len(decision.rejection.reformulation_suggestions) <= 3
    assert len(backend.relation_calls) == 0


def test_adjudicate_drops_hallucinated_anchors_and_vetoes() -> None:
    gate = RelationGate()
    session = _build_psychology_session(ROOT_CORPUS_ID)
    ancestors = [session.nodes[ROOT_CORPUS_ID]]

    # LLM gives inflated scores but cites only hallucinated anchor IDs!
    raw = RelationGateResponse(
        causal_continuity=0.95,
        mechanistic_framing=0.95,
        domain_integrity=0.95,
        scope_discipline=0.95,
        operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
        matched_anchor_ids=["nonexistent_anchor_1", "hallucinated_id"],
    )
    decision = gate.adjudicate(raw, ancestors, PSYCHOLOGY_ENVELOPE, "Some prompt")
    assert decision.decision == RelationDecisionKind.REJECT
    assert decision.matched_anchor_ids == []
    assert "matched_anchor_ids" in decision.scores.failed_floors
    assert decision.rejection is not None
    assert decision.rejection.rejection_code == RejectionCode.WEAK_RELATION


def test_adjudicate_enforces_hard_veto_floor_priority_and_tiers() -> None:
    gate = RelationGate()
    session = _build_psychology_session(ROOT_CORPUS_ID)
    ancestors = [session.nodes[ROOT_CORPUS_ID]]

    # 1. C3 < 0.55 with 0 verified anchors -> DOMAIN_JUMP with `boom drill` hint
    d_jump = gate.adjudicate(
        RelationGateResponse(
            causal_continuity=0.10,
            mechanistic_framing=0.90,
            domain_integrity=0.10,
            scope_discipline=0.80,
            matched_anchor_ids=[],
        ),
        ancestors,
        PSYCHOLOGY_ENVELOPE,
        "Explain Linux namespaces",
    )
    assert d_jump.decision == RelationDecisionKind.REJECT
    assert d_jump.rejection is not None
    assert d_jump.rejection.rejection_code == RejectionCode.DOMAIN_JUMP
    assert any("boom drill" in s for s in d_jump.rejection.reformulation_suggestions)

    # 2. C3 < 0.55 with >=1 verified anchor -> SURFACE_LEXICAL_DRIFT
    d_drift = gate.adjudicate(
        RelationGateResponse(
            causal_continuity=0.55,
            mechanistic_framing=0.70,
            domain_integrity=0.30,
            scope_discipline=0.60,
            matched_anchor_ids=["romantic_workplace_arenas"],
        ),
        ancestors,
        PSYCHOLOGY_ENVELOPE,
        "Corporate workplace promotion tactics",
    )
    assert d_drift.decision == RelationDecisionKind.REJECT
    assert d_drift.rejection is not None
    assert d_drift.rejection.rejection_code == RejectionCode.SURFACE_LEXICAL_DRIFT

    # 3. C2 < 0.45 -> NON_MECHANISTIC_OR_TRIVIA
    d_trivia = gate.adjudicate(
        RelationGateResponse(
            causal_continuity=0.60,
            mechanistic_framing=0.20,
            domain_integrity=0.70,
            scope_discipline=0.60,
            matched_anchor_ids=["grandiose_vs_vulnerable"],
        ),
        ancestors,
        PSYCHOLOGY_ENVELOPE,
        "List 10 famous celebrities",
    )
    assert d_trivia.decision == RelationDecisionKind.REJECT
    assert d_trivia.rejection is not None
    assert d_trivia.rejection.rejection_code == RejectionCode.NON_MECHANISTIC_OR_TRIVIA

    # 4. C4 < 0.40 -> SCOPE_EXPLOSION
    d_scope = gate.adjudicate(
        RelationGateResponse(
            causal_continuity=0.55,
            mechanistic_framing=0.60,
            domain_integrity=0.75,
            scope_discipline=0.20,
            matched_anchor_ids=["false_self"],
        ),
        ancestors,
        PSYCHOLOGY_ENVELOPE,
        "Summarize all of psychology",
    )
    assert d_scope.decision == RelationDecisionKind.REJECT
    assert d_scope.rejection is not None
    assert d_scope.rejection.rejection_code == RejectionCode.SCOPE_EXPLOSION

    # 5. All floors pass but composite < 0.60 -> WEAK_RELATION
    d_weak = gate.adjudicate(
        RelationGateResponse(
            causal_continuity=0.46,
            mechanistic_framing=0.46,
            domain_integrity=0.56,
            scope_discipline=0.41,
            matched_anchor_ids=["false_self"],
        ),
        ancestors,
        PSYCHOLOGY_ENVELOPE,
        "Vague loosely related question",
    )
    assert d_weak.decision == RelationDecisionKind.REJECT
    assert d_weak.rejection is not None
    assert d_weak.rejection.rejection_code == RejectionCode.WEAK_RELATION

    # 6. Composite >= 0.78 but 0.45 <= C1 < 0.70 -> ACCEPT_BRIDGED (NOT direct!)
    d_bridged_c1 = gate.adjudicate(
        RelationGateResponse(
            causal_continuity=0.65,
            mechanistic_framing=0.92,
            domain_integrity=0.92,
            scope_discipline=0.90,
            operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
            matched_anchor_ids=["false_self", "coldness_conditional_regard"],
            bridge_statement="",  # verify deterministic fallback synthesis
        ),
        ancestors,
        PSYCHOLOGY_ENVELOPE,
        "Clinical dismantling of false self",
    )
    assert d_bridged_c1.decision == RelationDecisionKind.ACCEPT_BRIDGED
    assert d_bridged_c1.bridge_statement is not None
    assert "False Self" in d_bridged_c1.bridge_statement

    # 7. Composite >= 0.78 and C1 >= 0.70 -> ACCEPT_DIRECT
    d_direct = gate.adjudicate(
        RelationGateResponse(
            causal_continuity=0.88,
            mechanistic_framing=0.86,
            domain_integrity=0.94,
            scope_discipline=0.85,
            operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
            matched_anchor_ids=["gender_socialization_caveat"],
        ),
        ancestors,
        PSYCHOLOGY_ENVELOPE,
        "Sons vs daughters maternal pathways",
    )
    assert d_direct.decision == RelationDecisionKind.ACCEPT_DIRECT
    assert d_direct.operator == FollowUpOperator.COMPARATIVE_INTERVENTION


@pytest.mark.parametrize(
    ("cursor_id", "prompt", "expected_decision", "expected_op", "expected_code"),
    [
        (
            BIFURCATION_ID,
            (
                "How does oscillation between grandiose and vulnerable states unfold "
                "under acute status loss?"
            ),
            RelationDecisionKind.ACCEPT_DIRECT,
            FollowUpOperator.MEDIATOR_MICRO_ZOOM,
            None,
        ),
        (
            ROOT_CORPUS_ID,
            (
                "How do identical maternal overprotection and coldness pathways diverge "
                "between sons and daughters?"
            ),
            RelationDecisionKind.ACCEPT_DIRECT,
            FollowUpOperator.COMPARATIVE_INTERVENTION,
            None,
        ),
        (
            ROOT_CORPUS_ID,
            (
                "Which clinical interventions dismantle the false self forged under "
                "maternal conditional regard?"
            ),
            RelationDecisionKind.ACCEPT_BRIDGED,
            FollowUpOperator.COMPARATIVE_INTERVENTION,
            None,
        ),
        (
            FATHER_TRIAD_ID,
            "How do adult sons of enmeshing mothers and passive fathers parent their own children?",
            RelationDecisionKind.ACCEPT_BRIDGED,
            FollowUpOperator.MODERATOR_EXPANSION,
            None,
        ),
        (
            ROOT_CORPUS_ID,
            "Explain how Linux namespaces isolate container processes.",
            RelationDecisionKind.REJECT,
            None,
            RejectionCode.DOMAIN_JUMP,
        ),
        (
            BIFURCATION_ID,
            "What are the best negotiation tactics to win a corporate workplace promotion?",
            RelationDecisionKind.REJECT,
            None,
            RejectionCode.SURFACE_LEXICAL_DRIFT,
        ),
        (
            ROOT_CORPUS_ID,
            "List 10 famous historical figures or celebrities who were narcissists.",
            RelationDecisionKind.REJECT,
            None,
            RejectionCode.NON_MECHANISTIC_OR_TRIVIA,
        ),
        (
            ROOT_CORPUS_ID,
            (
                "Summarize the entire history of clinical psychology and every DSM-5 "
                "personality disorder."
            ),
            RelationDecisionKind.REJECT,
            None,
            RejectionCode.SCOPE_EXPLOSION,
        ),
    ],
)
def test_concrete_8_row_verification_matrix_with_replay_backend(
    cursor_id: str,
    prompt: str,
    expected_decision: RelationDecisionKind,
    expected_op: FollowUpOperator | None,
    expected_code: RejectionCode | None,
) -> None:
    gate = RelationGate()
    backend = ReplayBackend()
    session = _build_psychology_session(cursor_id)

    decision = asyncio.run(gate.evaluate(backend, session, prompt))
    assert decision.decision == expected_decision
    if expected_op is not None:
        assert decision.operator == expected_op
        assert decision.bridge_statement
        assert len(decision.matched_anchor_ids) >= 1
    if expected_code is not None:
        assert decision.rejection is not None
        assert decision.rejection.rejection_code == expected_code
        assert 2 <= len(decision.rejection.reformulation_suggestions) <= 3
