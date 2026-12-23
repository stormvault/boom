"""Follow-up suggestion ranking, Jaccard deduplication, and strict 2..3 cardinality."""

from __future__ import annotations

import re

from boom_drill.backends.base import FollowUpCardinalityError
from boom_drill.models.domain import CausalAnchor, FollowUpOperator, FollowUpSuggestion

_TOKEN_RE = re.compile(r"[a-z0-9]+")

WEIGHT_DOMAIN_VALUE = 0.35
WEIGHT_ANCHOR_STRENGTH = 0.30
WEIGHT_DIAGRAM_SUITABILITY = 0.20
WEIGHT_NOVELTY = 0.15

DUPLICATE_JACCARD_CUTOFF = 0.72
UNVERIFIED_ANCHOR_PENALTY = 0.5


def tokenize_text(text: str) -> set[str]:
    """Extract normalized lowercase alphanumeric tokens for Jaccard similarity."""
    return set(_TOKEN_RE.findall(text.lower()))


def token_jaccard(text_a: str, text_b: str) -> float:
    """Compute token-level Jaccard similarity in [0.0, 1.0]."""
    tokens_a = tokenize_text(text_a)
    tokens_b = tokenize_text(text_b)
    if not tokens_a or not tokens_b:
        return 0.0
    union = tokens_a | tokens_b
    return len(tokens_a & tokens_b) / len(union)


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def rank_and_select_followups(
    candidates: list[FollowUpSuggestion],
    anchors: list[CausalAnchor],
    visited_prompts: list[str],
    target_count: int = 3,
) -> list[FollowUpSuggestion]:
    """Score, deduplicate, and select strictly 2..3 diverse high-domain-value follow-ups.

    Composite score:
      R(s) = 0.35 * V_domain + 0.30 * A_anchor + 0.20 * D_diagram + 0.15 * N_novelty

    - Candidates with max token-Jaccard > 0.72 against any visited prompt are pruned.
    - Anchor strength is penalized by 0.5x if none of ``s.anchor_ids`` matches an anchor
      in ``anchors``.
    - Greedily selects up to ``target_count`` (clamped to 2..3) enforcing unique
      ``operator`` values; relaxes operator uniqueness only if fewer than 2 survive.
    - Raises ``FollowUpCardinalityError`` if fewer than 2 non-duplicate candidates exist.
    """
    if not (2 <= target_count <= 3):
        raise ValueError(f"target_count must be 2 or 3, got {target_count}")

    valid_anchor_ids = {anchor.anchor_id for anchor in anchors}
    scored: list[FollowUpSuggestion] = []

    for candidate in candidates:
        max_jaccard = max(
            (token_jaccard(candidate.prompt, visited) for visited in visited_prompts),
            default=0.0,
        )
        if max_jaccard > DUPLICATE_JACCARD_CUTOFF:
            continue

        novelty = round(_clamp01(1.0 - max_jaccard), 6)
        has_verified_anchor = any(aid in valid_anchor_ids for aid in candidate.anchor_ids)
        effective_anchor_strength = (
            candidate.causal_anchor_strength
            if has_verified_anchor
            else candidate.causal_anchor_strength * UNVERIFIED_ANCHOR_PENALTY
        )
        effective_anchor_strength = round(_clamp01(effective_anchor_strength), 6)

        composite = round(
            _clamp01(
                WEIGHT_DOMAIN_VALUE * candidate.specific_domain_value
                + WEIGHT_ANCHOR_STRENGTH * effective_anchor_strength
                + WEIGHT_DIAGRAM_SUITABILITY * candidate.diagram_suitability
                + WEIGHT_NOVELTY * novelty
            ),
            6,
        )
        scored.append(
            candidate.model_copy(
                update={
                    "causal_anchor_strength": effective_anchor_strength,
                    "novelty_vs_visited": novelty,
                    "composite_score": composite,
                }
            )
        )

    # Sort descending by composite score, then specific domain value, then suggestion_id.
    scored.sort(
        key=lambda s: (-s.composite_score, -s.specific_domain_value, s.suggestion_id)
    )

    # Deduplicate near-identical prompts among the candidates themselves (keep higher scored).
    deduped: list[FollowUpSuggestion] = []
    for item in scored:
        if any(
            token_jaccard(item.prompt, kept.prompt) > DUPLICATE_JACCARD_CUTOFF
            for kept in deduped
        ):
            continue
        deduped.append(item)

    # Pass 1: greedy unique-operator selection up to target_count.
    selected: list[FollowUpSuggestion] = []
    seen_operators: set[FollowUpOperator] = set()
    leftovers: list[FollowUpSuggestion] = []

    for item in deduped:
        if item.operator not in seen_operators and len(selected) < target_count:
            selected.append(item)
            seen_operators.add(item.operator)
        else:
            leftovers.append(item)

    # Pass 2: if fewer than 2 survived unique-operator filtering, relax uniqueness to reach 2.
    if len(selected) < 2:
        for item in leftovers:
            selected.append(item)
            if len(selected) >= 2:
                break

    if len(selected) < 2:
        raise FollowUpCardinalityError(
            f"Follow-up ranker produced {len(selected)} candidate(s) after pruning "
            f"(minimum required is 2)."
        )

    return selected[:target_count]
