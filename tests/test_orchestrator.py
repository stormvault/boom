"""Tests for DrillDownEngine 12-state FSM, repair loop, backtracking, and corpus import."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from boom_drill.backends.base import ArtifactValidationError, BackendConfig
from boom_drill.backends.mock import MockBackend
from boom_drill.backends.replay import (
    BIFURCATION_ID,
    FATHER_TRIAD_ID,
    ROOT_CORPUS_ID,
    ReplayBackend,
)
from boom_drill.engine.orchestrator import DrillDownEngine
from boom_drill.html.validator import validate_artifact_html
from boom_drill.models.domain import (
    ArtifactFlavor,
    DiagramTopology,
    GenerateNodeRequest,
    InputKind,
    RejectionCode,
    RelationDecisionKind,
    SessionState,
    ValidationIssue,
)
from boom_drill.prompts.templates import (
    build_generate_node_prompts,
    build_relation_gate_prompts,
    build_seed_expand_prompts,
)
from boom_drill.session.store import SessionStore

PSYCHOLOGY_DIR = Path("/home/self/git/boom/psychology")


def _make_store(tmp_path: Path) -> SessionStore:
    return SessionStore(
        state_dir=tmp_path / "state",
        data_dir=tmp_path / "data",
    )


def test_full_replay_drilldown_branching_rejection_and_bridged_generation(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    backend = ReplayBackend(BackendConfig(backend="replay", corpus_dir=PSYCHOLOGY_DIR))
    engine = DrillDownEngine(backend, store)

    session = engine.create_session()
    assert session.state == SessionState.IDLE

    # 1. Interactive single-word seed returns 3 candidates without committing root yet
    seed_step = asyncio.run(engine.start_root(session, "narcissism", auto_expand=False))
    assert seed_step.outcome == "seed_candidates"
    assert seed_step.seed_expansion is not None
    assert len(seed_step.seed_expansion.candidates) == 3
    assert session.state == SessionState.EXPAND_SINGLE_WORD_SEED
    assert session.root_node_id is None

    # 2. Confirm rank 1 -> generates root aaf30a58e9e55b7c with 3 follow-ups
    root_step = asyncio.run(
        engine.confirm_seed_selection(
            session,
            seed_step.seed_expansion,
            selected_rank=1,
            raw_seed_input="narcissism",
        )
    )
    assert root_step.outcome == "generated"
    assert root_step.node is not None
    assert root_step.node.node_id == ROOT_CORPUS_ID
    assert root_step.node.input_kind == InputKind.SINGLE_WORD_SEED
    assert root_step.node.raw_user_input == "narcissism"
    assert root_step.node.canonical_prompt != "narcissism"
    assert 2 <= len(root_step.node.followups) <= 3
    assert session.cursor_node_id == ROOT_CORPUS_ID
    assert session.state == SessionState.AWAIT_NEXT_ACTION

    # 3. Select follow-up [1] -> Father triad (c6a462a14546fbbd)
    child_a_step = asyncio.run(engine.select_followup(session, 1))
    assert child_a_step.outcome == "generated"
    assert child_a_step.node is not None
    assert child_a_step.node.node_id == FATHER_TRIAD_ID
    assert child_a_step.node.parent_id == ROOT_CORPUS_ID
    assert child_a_step.node.depth == 1
    assert session.cursor_node_id == FATHER_TRIAD_ID

    # 4. Backtrack to root and select [2] -> Grandiose vs Vulnerable (357e7709832db0ea)
    back = engine.backtrack(session, ROOT_CORPUS_ID)
    assert back.node_id == ROOT_CORPUS_ID
    assert session.cursor_node_id == ROOT_CORPUS_ID

    child_b_step = asyncio.run(engine.select_followup(session, 2))
    assert child_b_step.outcome == "generated"
    assert child_b_step.node is not None
    assert child_b_step.node.node_id == BIFURCATION_ID
    assert child_b_step.node.parent_id == ROOT_CORPUS_ID
    assert len(session.nodes) == 3
    assert len(session.edges) == 2

    # 5. Rejected custom prompt logs audit attempt WITHOUT moving cursor or adding a node
    rej_step = asyncio.run(
        engine.submit_custom_followup(
            session,
            "Explain how Linux namespaces isolate container processes.",
        )
    )
    assert rej_step.outcome == "rejected"
    assert rej_step.node is None
    assert rej_step.relation_decision is not None
    assert rej_step.relation_decision.rejection is not None
    assert rej_step.relation_decision.rejection.rejection_code == RejectionCode.DOMAIN_JUMP
    assert session.cursor_node_id == BIFURCATION_ID
    assert len(session.nodes) == 3
    assert len(session.nodes[BIFURCATION_ID].rejected_attempts) == 1

    # 6. Bridged custom prompt generates a valid portable_v1 HTML artifact on disk
    engine.backtrack(session, ROOT_CORPUS_ID)
    bridged_prompt = (
        "Which therapeutic interventions dismantle the false self forged under "
        "maternal conditional regard?"
    )
    bridged_step = asyncio.run(engine.submit_custom_followup(session, bridged_prompt))
    assert bridged_step.outcome == "generated"
    assert bridged_step.node is not None
    assert bridged_step.relation_decision is not None
    assert bridged_step.relation_decision.decision == RelationDecisionKind.ACCEPT_BRIDGED
    assert bridged_step.relation_decision.bridge_statement
    assert bridged_step.node.diagram_meta.flavor == ArtifactFlavor.PORTABLE_V1

    saved_html = Path(bridged_step.node.diagram_meta.artifact_path).read_text(encoding="utf-8")
    report = validate_artifact_html(saved_html, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    assert report.passed is True

    # Reload session from disk and confirm full DAG integrity
    reloaded = store.load(session.session_id)
    assert len(reloaded.nodes) == 4
    assert len(reloaded.edges) == 3
    assert len(reloaded.nodes[BIFURCATION_ID].rejected_attempts) == 1


def test_validation_repair_loop_recovers_on_second_attempt(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    backend = MockBackend(inject_invalid_html_once=True)
    engine = DrillDownEngine(backend, store, max_repair_attempts=1)

    session = engine.create_session()
    result = asyncio.run(
        engine.start_root(
            session,
            "How do feedback loops stabilize homeostatic regulation under stress?",
        )
    )
    assert result.outcome == "generated"
    assert result.node is not None
    assert result.validation_report is not None
    assert result.validation_report.passed is True
    assert len(backend.generate_calls) == 2
    assert backend.generate_calls[0].repair_feedback == []
    failed_ids = {issue.check_id for issue in backend.generate_calls[1].repair_feedback}
    assert "SEC_NO_UNSAFE_DOM" in failed_ids
    assert "SVG_TOKEN_COLORS" in failed_ids


def test_validation_repair_exhaustion_raises_without_writing_broken_html(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    backend = MockBackend(inject_invalid_html_always=True)
    engine = DrillDownEngine(backend, store, max_repair_attempts=1)

    session = engine.create_session()
    with pytest.raises(ArtifactValidationError) as exc_info:
        asyncio.run(
            engine.start_root(
                session,
                "How do feedback loops stabilize homeostatic regulation under stress?",
            )
        )

    assert exc_info.value.report is not None
    assert exc_info.value.report.passed is False
    assert len(backend.generate_calls) == 2
    assert session.root_node_id is None
    assert list((tmp_path / "data").rglob("*.html")) == []


def test_import_corpus_session_builds_3_node_psychology_dag(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    backend = ReplayBackend(BackendConfig(backend="replay", corpus_dir=PSYCHOLOGY_DIR))
    engine = DrillDownEngine(backend, store)

    session = engine.import_corpus_session(PSYCHOLOGY_DIR)
    assert session.root_node_id == ROOT_CORPUS_ID
    assert session.cursor_node_id == ROOT_CORPUS_ID
    assert set(session.nodes) == {ROOT_CORPUS_ID, FATHER_TRIAD_ID, BIFURCATION_ID}
    assert session.nodes[ROOT_CORPUS_ID].depth == 0
    assert session.nodes[FATHER_TRIAD_ID].parent_id == ROOT_CORPUS_ID
    assert session.nodes[BIFURCATION_ID].parent_id == ROOT_CORPUS_ID
    assert len(session.edges) == 2
    assert session.state == SessionState.AWAIT_NEXT_ACTION

    # Persisted cleanly in store
    loaded = store.load(session.session_id)
    assert loaded.root_node_id == ROOT_CORPUS_ID
    assert len(loaded.nodes) == 3


def test_prompt_templates_encode_core_invariants() -> None:
    from boom_drill.models.domain import (
        AncestorSummary,
        CausalAnchor,
        RelationGateRequest,
        SeedExpandRequest,
        ThematicEnvelope,
    )

    s_sys, s_usr = build_seed_expand_prompts(SeedExpandRequest(seed_word="narcissism"))
    assert "STRICTLY 3" in s_sys
    assert "narcissism" in s_usr

    env = ThematicEnvelope(
        domain="Psychology",
        core_phenomenon="Narcissism",
        key_constructs=["false self"],
    )
    anc = AncestorSummary(
        node_id=ROOT_CORPUS_ID,
        depth=0,
        canonical_prompt="Root prompt",
        title="Root Title",
        key_anchors=[
            CausalAnchor(
                anchor_id="false_self",
                label="False Self",
                kind="mediator",
                summary="Performative armor.",
            )
        ],
    )
    rg_sys, rg_usr = build_relation_gate_prompts(
        RelationGateRequest(
            candidate_prompt="How do interventions dismantle the false self?",
            thematic_envelope=env,
            ancestors=[anc],
        )
    )
    assert "causal_continuity" in rg_sys and "domain_integrity" in rg_sys
    assert "false_self" in rg_usr

    gn_sys, gn_usr = build_generate_node_prompts(
        GenerateNodeRequest(
            canonical_prompt="How do interventions dismantle the false self?",
            thematic_envelope=env,
            ancestors=[anc],
            bridge_statement="Bridges etiology to clinical repair.",
            preferred_topology=DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE,
            repair_feedback=[
                ValidationIssue(
                    check_id="SEC_NO_UNSAFE_DOM",
                    severity="error",
                    message="Remove innerHTML usage.",
                )
            ],
            offline_html=True,
        )
    )
    assert "window.pageVault" in gn_sys
    assert "'viz.state'" in gn_sys
    assert "innerHTML" in gn_sys
    assert "REPAIR REQUIRED" in gn_usr
    assert "SEC_NO_UNSAFE_DOM" in gn_usr
    assert "Bridges etiology to clinical repair." in gn_usr
