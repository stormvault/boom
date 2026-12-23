"""Tests for ReplayBackend over real `/home/self/git/boom/psychology/` HTML artifacts."""

from __future__ import annotations

import asyncio
from pathlib import Path

from boom_drill.backends.base import BackendConfig
from boom_drill.backends.replay import (
    BIFURCATION_ID,
    FATHER_TRIAD_ID,
    ROOT_CORPUS_ID,
    ReplayBackend,
)
from boom_drill.html.packer import pack_portable_artifact
from boom_drill.html.validator import validate_artifact_html
from boom_drill.models.domain import (
    ArtifactFlavor,
    GenerateNodeRequest,
    SeedExpandRequest,
)

PSYCHOLOGY_DIR = Path("/home/self/git/boom/psychology")


def test_replay_backend_loads_real_corpus_files_verbatim() -> None:
    backend = ReplayBackend(BackendConfig(backend="replay", corpus_dir=PSYCHOLOGY_DIR))
    health = asyncio.run(backend.check_health())
    assert health.available is True
    assert set(health.details["loaded_node_ids"]) == {
        ROOT_CORPUS_ID,
        FATHER_TRIAD_ID,
        BIFURCATION_ID,
    }


def test_replay_seed_expansion_and_exact_lineage_playback() -> None:
    backend = ReplayBackend(BackendConfig(backend="replay", corpus_dir=PSYCHOLOGY_DIR))

    # 1. Single-word seed "narcissism" -> Rank 1 matches exact root prompt
    expanded = asyncio.run(backend.expand_seed(SeedExpandRequest(seed_word="narcissism")))
    assert len(expanded.candidates) == 3
    root_prompt = expanded.candidates[0].canonical_prompt
    assert "mothers' characteristics" in root_prompt

    # 2. Root generation replays exact disk bytes of aaf30a58e9e55b7c
    root_resp = asyncio.run(
        backend.generate_node(GenerateNodeRequest(canonical_prompt=root_prompt))
    )
    assert root_resp.fixed_node_id == ROOT_CORPUS_ID
    assert root_resp.raw_legacy_html == (
        PSYCHOLOGY_DIR / f"interactive_visual_im_{ROOT_CORPUS_ID}.html"
    ).read_text(encoding="utf-8")
    assert len(root_resp.extracted_anchors) >= 10
    assert len(root_resp.candidate_followups) == 3

    # 3. Follow-up [1] -> c6a462a14546fbbd, Follow-up [2] -> 357e7709832db0ea
    father_prompt = root_resp.candidate_followups[0].prompt
    bif_prompt = root_resp.candidate_followups[1].prompt

    child_a = asyncio.run(
        backend.generate_node(GenerateNodeRequest(canonical_prompt=father_prompt))
    )
    assert child_a.fixed_node_id == FATHER_TRIAD_ID
    assert child_a.raw_legacy_html == (
        PSYCHOLOGY_DIR / f"interactive_visual_im_{FATHER_TRIAD_ID}.html"
    ).read_text(encoding="utf-8")

    child_b = asyncio.run(backend.generate_node(GenerateNodeRequest(canonical_prompt=bif_prompt)))
    assert child_b.fixed_node_id == BIFURCATION_ID
    assert child_b.raw_legacy_html == (
        PSYCHOLOGY_DIR / f"interactive_visual_im_{BIFURCATION_ID}.html"
    ).read_text(encoding="utf-8")


def test_replay_synthesizes_validator_passing_portable_v1_for_novel_custom_prompt() -> None:
    backend = ReplayBackend(BackendConfig(backend="replay", corpus_dir=PSYCHOLOGY_DIR))
    novel_prompt = (
        "Which therapeutic interventions dismantle the false self forged under "
        "maternal conditional regard?"
    )
    bridge = (
        "Bridges from False Self Construction forged under Emotional Coldness & "
        "Conditional Regard to targeted clinical repair levers."
    )

    resp = asyncio.run(
        backend.generate_node(
            GenerateNodeRequest(
                canonical_prompt=novel_prompt,
                bridge_statement=bridge,
            )
        )
    )
    assert resp.raw_legacy_html is None
    assert resp.widget is not None
    assert resp.fixed_node_id is not None
    assert len(resp.candidate_followups) == 3

    packed = pack_portable_artifact(
        node_id=resp.fixed_node_id,
        canonical_prompt=novel_prompt,
        answer_markdown=resp.answer_markdown,
        widget=resp.widget,
        offline_html=True,
    )
    report = validate_artifact_html(packed, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    assert report.passed is True, f"Unexpected validation issues: {report.issues}"
    assert [i for i in report.issues if i.severity in {"error", "warning"}] == []
