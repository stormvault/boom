"""Tests for single-word seed detection and follow-up suggestion ranker."""

from __future__ import annotations

import pytest

from boom_drill.backends.base import FollowUpCardinalityError
from boom_drill.engine.followup_ranker import (
    rank_and_select_followups,
    token_jaccard,
)
from boom_drill.engine.seed import clean_seed_input, is_single_word_seed
from boom_drill.models.domain import (
    CausalAnchor,
    DiagramTopology,
    FollowUpOperator,
    FollowUpSuggestion,
)


def _sample_anchors() -> list[CausalAnchor]:
    return [
        CausalAnchor(
            anchor_id="maternal_enmeshment",
            label="Maternal Enmeshment",
            kind="pathway",
            summary="Covert role reversal drafting the son as emotional regulator.",
        ),
        CausalAnchor(
            anchor_id="paternal_care_buffer",
            label="Paternal Care Buffer",
            kind="moderator",
            summary="Engaged father buffering maternal distortion.",
        ),
        CausalAnchor(
            anchor_id="grandiose_vs_vulnerable",
            label="Grandiose vs Vulnerable",
            kind="outcome",
            summary="Terminal phenotype divergence.",
        ),
    ]


def _make_suggestion(
    sid: str,
    prompt: str,
    operator: FollowUpOperator,
    anchor_ids: list[str],
    *,
    v: float = 0.85,
    a: float = 0.85,
    d: float = 0.85,
) -> FollowUpSuggestion:
    return FollowUpSuggestion(
        suggestion_id=sid,
        title=f"Title {sid}",
        prompt=prompt,
        operator=operator,
        anchor_ids=anchor_ids,
        target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
        rationale="Grounded causal extension for testing.",
        specific_domain_value=v,
        causal_anchor_strength=a,
        diagram_suitability=d,
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("narcissism", True),
        ("  enmeshment  ", True),
        ('"self-efficacy"', True),
        ("'father-hunger'", True),
        ("apoptosis", True),
        ("stagflation", True),
        ("a", False),
        ("", False),
        ("   ", False),
        ("maternal narcissism", False),
        ("narcissism?", False),
        ("12345", False),
        ("How does paternal care buffer overvaluation?", False),
    ],
)
def test_is_single_word_seed(raw: str, expected: bool) -> None:
    assert is_single_word_seed(raw) is expected


def test_clean_seed_input_strips_matched_quotes() -> None:
    assert clean_seed_input('  "father-hunger"  ') == "father-hunger"
    assert clean_seed_input("  'narcissism' ") == "narcissism"


def test_ranker_enforces_composite_formula_and_unverified_anchor_penalty() -> None:
    anchors = _sample_anchors()
    verified = _make_suggestion(
        "s_verified",
        "How does paternal care buffer maternal enmeshment inside the family triad?",
        FollowUpOperator.MODERATOR_EXPANSION,
        ["paternal_care_buffer"],
        v=0.80,
        a=0.80,
        d=0.80,
    )
    unverified = _make_suggestion(
        "s_unverified",
        "How do grandiose and vulnerable defenses diverge across workplace hierarchies?",
        FollowUpOperator.PHENOTYPE_BIFURCATION,
        ["hallucinated_anchor"],
        v=0.80,
        a=0.80,
        d=0.80,
    )

    selected = rank_and_select_followups([unverified, verified], anchors, visited_prompts=[])
    assert len(selected) == 2
    assert selected[0].suggestion_id == "s_verified"
    assert selected[1].suggestion_id == "s_unverified"
    # Verified: 0.35*0.8 + 0.30*0.8 + 0.20*0.8 + 0.15*1.0 = 0.83
    assert selected[0].composite_score == pytest.approx(0.83, abs=1e-5)
    # Unverified anchor halved: 0.8 -> 0.4;
    # composite = 0.35*0.8 + 0.30*0.4 + 0.20*0.8 + 0.15*1.0 = 0.71
    assert selected[1].causal_anchor_strength == pytest.approx(0.40, abs=1e-5)
    assert selected[1].composite_score == pytest.approx(0.71, abs=1e-5)


def test_ranker_enforces_unique_operator_diversity_and_3_item_cap() -> None:
    anchors = _sample_anchors()
    candidates = [
        _make_suggestion(
            "mod_high",
            "How does an absent father accelerate maternal enmeshment in sons?",
            FollowUpOperator.MODERATOR_EXPANSION,
            ["maternal_enmeshment"],
            v=0.95,
            a=0.95,
            d=0.95,
        ),
        _make_suggestion(
            "mod_second",
            "How does sibling birth order moderate maternal overprotection dynamics?",
            FollowUpOperator.MODERATOR_EXPANSION,
            ["maternal_enmeshment"],
            v=0.94,
            a=0.94,
            d=0.94,
        ),
        _make_suggestion(
            "bif_one",
            "How do grandiose and vulnerable masks diverge in romantic and workplace arenas?",
            FollowUpOperator.PHENOTYPE_BIFURCATION,
            ["grandiose_vs_vulnerable"],
            v=0.88,
            a=0.88,
            d=0.88,
        ),
        _make_suggestion(
            "med_one",
            "What feedback loop drives grandiose-vulnerable oscillation under acute status loss?",
            FollowUpOperator.MEDIATOR_MICRO_ZOOM,
            ["grandiose_vs_vulnerable"],
            v=0.82,
            a=0.82,
            d=0.82,
        ),
        _make_suggestion(
            "comp_one",
            "How do identical maternal pathways diverge between sons and daughters?",
            FollowUpOperator.COMPARATIVE_INTERVENTION,
            ["maternal_enmeshment"],
            v=0.78,
            a=0.78,
            d=0.78,
        ),
    ]

    selected = rank_and_select_followups(candidates, anchors, visited_prompts=[], target_count=3)
    assert len(selected) == 3
    ids = [s.suggestion_id for s in selected]
    assert ids == ["mod_high", "bif_one", "med_one"]
    assert len({s.operator for s in selected}) == 3


def test_ranker_prunes_visited_duplicates_and_relaxes_operator_uniqueness_for_floor() -> None:
    anchors = _sample_anchors()
    visited = ["How does an absent father accelerate maternal enmeshment in sons?"]
    candidates = [
        _make_suggestion(
            "dup_visited",
            "How does an absent father accelerate maternal enmeshment in sons?",
            FollowUpOperator.MODERATOR_EXPANSION,
            ["maternal_enmeshment"],
            v=0.99,
            a=0.99,
            d=0.99,
        ),
        _make_suggestion(
            "same_op_1",
            "How does acute ego injury flip grandiose bravado into vulnerable collapse?",
            FollowUpOperator.MEDIATOR_MICRO_ZOOM,
            ["grandiose_vs_vulnerable"],
            v=0.90,
            a=0.90,
            d=0.90,
        ),
        _make_suggestion(
            "same_op_2",
            "How does childhood shame conditioning lock the false self during adolescence?",
            FollowUpOperator.MEDIATOR_MICRO_ZOOM,
            ["maternal_enmeshment"],
            v=0.85,
            a=0.85,
            d=0.85,
        ),
    ]

    selected = rank_and_select_followups(candidates, anchors, visited_prompts=visited)
    assert len(selected) == 2
    assert {s.suggestion_id for s in selected} == {"same_op_1", "same_op_2"}


def test_ranker_raises_cardinality_error_when_fewer_than_2_survive() -> None:
    anchors = _sample_anchors()
    visited = [
        "How does an absent father accelerate maternal enmeshment in sons?",
        "How do grandiose and vulnerable masks diverge in romantic arenas?",
    ]
    candidates = [
        _make_suggestion(
            "dup1",
            "How does an absent father accelerate maternal enmeshment in sons?",
            FollowUpOperator.MODERATOR_EXPANSION,
            ["maternal_enmeshment"],
        ),
        _make_suggestion(
            "unique_only_one",
            "Which therapeutic interventions dismantle the false self over time?",
            FollowUpOperator.COMPARATIVE_INTERVENTION,
            ["maternal_enmeshment"],
        ),
    ]

    with pytest.raises(FollowUpCardinalityError):
        rank_and_select_followups(candidates, anchors, visited_prompts=visited)


def test_ranker_validates_target_count_and_token_jaccard() -> None:
    assert token_jaccard("alpha beta gamma", "alpha beta delta") == pytest.approx(0.5)
    assert token_jaccard("", "alpha") == 0.0

    with pytest.raises(ValueError, match="target_count"):
        rank_and_select_followups([], _sample_anchors(), [], target_count=4)
