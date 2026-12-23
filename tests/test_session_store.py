"""Tests for exploration DAG graph operations and atomic flock SessionStore."""

from __future__ import annotations

import os
import stat
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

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
    InputKind,
    RejectedAttempt,
    RejectionCode,
    RelationRejection,
    RelationScores,
    SessionState,
    ThematicEnvelope,
)
from boom_drill.session.graph import (
    add_node_to_session,
    ancestor_chain,
    children_of,
    collected_anchors,
    move_cursor,
    record_rejected_attempt,
    to_ancestor_summaries,
)
from boom_drill.session.store import SessionStore


def _make_node(
    node_id: str,
    *,
    parent_id: str | None,
    depth: int,
    anchor_id: str,
    title: str = "Node Title",
    created_at: datetime | None = None,
) -> ExplorationNode:
    sugs = [
        FollowUpSuggestion(
            suggestion_id=f"s1_{node_id[:4]}",
            title="Moderator Expansion",
            prompt="How does a paternal moderator interact with the maternal pathway?",
            operator=FollowUpOperator.MODERATOR_EXPANSION,
            anchor_ids=[anchor_id],
            target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
            rationale="Promotes a boundary condition to an axis.",
            specific_domain_value=0.9,
            causal_anchor_strength=0.9,
            diagram_suitability=0.9,
        ),
        FollowUpSuggestion(
            suggestion_id=f"s2_{node_id[:4]}",
            title="Phenotype Split",
            prompt="How do grandiose and vulnerable phenotypes diverge across contexts?",
            operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
            anchor_ids=[anchor_id],
            target_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
            rationale="Tracks adult arena divergence.",
            specific_domain_value=0.88,
            causal_anchor_strength=0.85,
            diagram_suitability=0.92,
        ),
    ]
    return ExplorationNode(
        node_id=node_id,
        parent_id=parent_id,
        depth=depth,
        input_kind=InputKind.ROOT_PROMPT if depth == 0 else InputKind.SUGGESTED_FOLLOWUP,
        raw_user_input=f"prompt for {node_id}",
        canonical_prompt=f"Canonical mechanistic prompt for {node_id}.",
        answer_markdown="Opening.\n\n## One\n\n## Two\n\n---\n\nExplore.",
        answer_anatomy=AnswerAnatomy(
            opening_vignette="Opening.",
            mechanism_headings=["One", "Two"],
            prose_before_diagram="Opening.\n\n## One\n\n## Two",
            diagram_intro_bridge="Explore.",
            word_count=8,
        ),
        diagram_meta=DiagramArtifactMeta(
            node_id=node_id,
            filename=f"interactive_visual_im_{node_id}.html",
            artifact_path=f"/tmp/interactive_visual_im_{node_id}.html",
            sha256="b" * 64,
            flavor=ArtifactFlavor.PORTABLE_V1,
            title=title,
            topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
            viewbox="0 0 680 468",
            control_labels=["A", "B"],
            byte_size=4096,
        ),
        extracted_anchors=[
            CausalAnchor(
                anchor_id=anchor_id,
                label=f"Anchor {anchor_id}",
                kind="pathway",
                summary="Mechanistic anchor summary.",
            )
        ],
        followups=sugs,
        created_at=created_at or datetime.now(UTC),
    )


def _new_session(session_id: str, created_at: datetime | None = None) -> ExplorationSession:
    ts = created_at or datetime.now(UTC)
    return ExplorationSession(
        session_id=session_id,
        thematic_envelope=ThematicEnvelope(
            domain="Developmental Psychology",
            core_phenomenon="Narcissism",
            key_constructs=["overvaluation", "enmeshment"],
            seed_word="narcissism",
        ),
        state=SessionState.IDLE,
        created_at=ts,
        updated_at=ts,
    )


def test_dag_branching_backtracking_and_rejection_invariants() -> None:
    base_time = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    session = _new_session("1111111111111111", created_at=base_time)

    root = _make_node(
        "aaf30a58e9e55b7c",
        parent_id=None,
        depth=0,
        anchor_id="maternal_enmeshment",
        title="Root Maternal DAG",
        created_at=base_time,
    )
    add_node_to_session(session, root)
    assert session.root_node_id == root.node_id
    assert session.cursor_node_id == root.node_id

    child_a = _make_node(
        "c6a462a14546fbbd",
        parent_id=root.node_id,
        depth=1,
        anchor_id="paternal_care_buffer",
        title="Father Triad",
        created_at=base_time + timedelta(seconds=10),
    )
    edge_a = ExplorationEdge(
        source_id=root.node_id,
        target_id=child_a.node_id,
        operator=FollowUpOperator.MODERATOR_EXPANSION,
        matched_anchor_ids=["maternal_enmeshment"],
        bridge_statement="Promotes father stance to orthogonal axis.",
        coherence_score=1.0,
    )
    add_node_to_session(session, child_a, edge=edge_a)
    assert session.cursor_node_id == child_a.node_id

    # Backtrack to root and branch to Child B
    moved = move_cursor(session, root.node_id)
    assert moved.node_id == root.node_id
    assert session.cursor_node_id == root.node_id

    child_b = _make_node(
        "357e7709832db0ea",
        parent_id=root.node_id,
        depth=1,
        anchor_id="grandiose_vs_vulnerable",
        title="Ego Threat Bifurcation",
        created_at=base_time + timedelta(seconds=20),
    )
    edge_b = ExplorationEdge(
        source_id=root.node_id,
        target_id=child_b.node_id,
        operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
        matched_anchor_ids=["maternal_enmeshment"],
        bridge_statement="Splits outcomes across dating and workplace arenas.",
        coherence_score=1.0,
    )
    add_node_to_session(session, child_b, edge=edge_b)

    # Grandchild off Child A
    grand = _make_node(
        "deadbeef00001111",
        parent_id=child_a.node_id,
        depth=2,
        anchor_id="adolescent_ambush",
        title="Adolescent Ambush Loop",
        created_at=base_time + timedelta(seconds=30),
    )
    add_node_to_session(session, grand)

    chain = ancestor_chain(session, grand.node_id)
    assert [n.node_id for n in chain] == [root.node_id, child_a.node_id, grand.node_id]

    summaries = to_ancestor_summaries(chain)
    assert [s.depth for s in summaries] == [0, 1, 2]
    assert summaries[1].title == "Father Triad"

    anchors = collected_anchors(session, grand.node_id)
    assert [a.anchor_id for a in anchors] == [
        "maternal_enmeshment",
        "paternal_care_buffer",
        "adolescent_ambush",
    ]
    assert [n.node_id for n in children_of(session, root.node_id)] == [
        child_a.node_id,
        child_b.node_id,
    ]

    # Rejected attempt must NEVER move cursor or add a node
    cursor_before = session.cursor_node_id
    node_count_before = len(session.nodes)
    attempt = RejectedAttempt(
        raw_prompt="Explain Linux namespaces.",
        parent_node_id=grand.node_id,
        rejection=RelationRejection(
            rejection_code=RejectionCode.DOMAIN_JUMP,
            scores=RelationScores(
                causal_continuity=0.0,
                mechanistic_framing=0.8,
                domain_integrity=0.0,
                scope_discipline=0.5,
                composite=0.275,
                failed_floors=["domain_integrity", "causal_continuity"],
            ),
            diagnosis="Unrelated Linux kernel domain.",
            reformulation_suggestions=[
                "Explore adolescent ambush mechanics instead.",
                "Run `boom drill 'Linux namespaces'` in a new session.",
            ],
        ),
        timestamp=datetime.now(UTC),
    )
    record_rejected_attempt(session, attempt)
    assert session.cursor_node_id == cursor_before
    assert len(session.nodes) == node_count_before
    assert len(session.nodes[grand.node_id].rejected_attempts) == 1

    # Invalid operations raise cleanly
    with pytest.raises(ValueError, match="already has root_node_id"):
        add_node_to_session(
            session,
            _make_node("2222222222222222", parent_id=None, depth=0, anchor_id="dup_root"),
        )
    with pytest.raises(KeyError):
        move_cursor(session, "9999999999999999")
    with pytest.raises(ValueError, match="depth mismatch"):
        add_node_to_session(
            session,
            _make_node("3333333333333333", parent_id=root.node_id, depth=3, anchor_id="bad_depth"),
        )


def test_session_store_save_load_list_rebuild_delete_and_artifacts(tmp_path: Path) -> None:
    store = SessionStore(state_dir=tmp_path / "state", data_dir=tmp_path / "data")
    assert store.list_sessions() == []

    t1 = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 22, 11, 0, tzinfo=UTC)
    s1 = _new_session("aaaaaaaaaaaaaaaa", created_at=t1)
    s2 = _new_session("bbbbbbbbbbbbbbbb", created_at=t2)
    add_node_to_session(
        s2,
        _make_node("aaf30a58e9e55b7c", parent_id=None, depth=0, anchor_id="root_anchor"),
    )

    p1 = store.save(s1)
    store.save(s2)
    assert stat.S_IMODE(os.lstat(p1).st_mode) == 0o600
    assert stat.S_IMODE(os.lstat(store.index_path).st_mode) == 0o600

    loaded = store.load(s2.session_id)
    assert loaded.session_id == s2.session_id
    assert len(loaded.nodes) == 1

    listed = store.list_sessions()
    assert [e.session_id for e in listed] == [s2.session_id, s1.session_id]
    assert listed[0].node_count == 1
    assert listed[0].domain == "Developmental Psychology"

    # Corrupt index.json -> list_sessions recovers by rebuilding from sessions/*.json
    store.index_path.write_text("{corrupt json", encoding="utf-8")
    rebuilt = store.list_sessions()
    assert {e.session_id for e in rebuilt} == {s1.session_id, s2.session_id}

    # Write artifact HTML to default data_dir and custom out_dir
    art_default = store.write_artifact_html(
        s2.session_id,
        "aaf30a58e9e55b7c",
        "<!-- Prompt:\nP\n-->\n<!-- Answer:\nA\n-->\n<!DOCTYPE html>",
    )
    assert art_default.name == "interactive_visual_im_aaf30a58e9e55b7c.html"
    assert art_default.is_file()
    assert stat.S_IMODE(os.lstat(art_default).st_mode) == 0o644

    custom_dir = tmp_path / "exported"
    art_custom = store.write_artifact_html(
        s2.session_id,
        "c6a462a14546fbbd",
        "<html></html>",
        out_dir=custom_dir,
    )
    assert art_custom == custom_dir / "interactive_visual_im_c6a462a14546fbbd.html"

    # Delete removes session, index entry, and optionally artifacts
    assert store.delete(s2.session_id, delete_artifacts=True) is True
    assert store.delete(s2.session_id) is False
    assert not art_default.exists()
    with pytest.raises(FileNotFoundError):
        store.load(s2.session_id)

    # Path traversal / invalid IDs rejected
    with pytest.raises(ValueError, match="Invalid 16-hex"):
        store.load("../escape")
    with pytest.raises(ValueError, match="Invalid 16-hex"):
        store.write_artifact_html("bad", "aaf30a58e9e55b7c", "<html/>")


def test_session_store_concurrent_saves_are_flock_safe(tmp_path: Path) -> None:
    store = SessionStore(state_dir=tmp_path / "state", data_dir=tmp_path / "data")
    session_ids = [f"{i:016x}" for i in range(1, 13)]

    def _save_one(sid: str) -> None:
        store.save(_new_session(sid))

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(_save_one, session_ids))

    listed = store.list_sessions()
    assert {e.session_id for e in listed} == set(session_ids)
