"""Hybrid Thematic Coherence / Relation Gate with Python-enforced veto floors."""

from __future__ import annotations

from boom_drill.backends.base import NeonBackend
from boom_drill.engine.followup_ranker import token_jaccard
from boom_drill.models.domain import (
    CausalAnchor,
    ExplorationNode,
    ExplorationSession,
    FollowUpOperator,
    RejectionCode,
    RelationDecision,
    RelationDecisionKind,
    RelationGateRequest,
    RelationGateResponse,
    RelationRejection,
    RelationScores,
    ThematicEnvelope,
)
from boom_drill.session.graph import ancestor_chain, to_ancestor_summaries


class RelationGate:
    """Two-stage hybrid Relation Gate (deterministic Stage 0 + Python-adjudicated Stage 1)."""

    # Composite weights
    W_CAUSAL = 0.35
    W_MECHANISTIC = 0.25
    W_DOMAIN = 0.25
    W_SCOPE = 0.15

    # Hard veto floors
    FLOOR_CAUSAL = 0.45
    FLOOR_MECHANISTIC = 0.45
    FLOOR_DOMAIN = 0.55
    FLOOR_SCOPE = 0.40

    # Composite score tiers
    TIER_DIRECT_COMPOSITE = 0.78
    TIER_DIRECT_CAUSAL = 0.70
    TIER_BRIDGED_COMPOSITE = 0.60

    # Stage 0 deterministic thresholds
    MIN_PROMPT_CHARS = 4
    DUPLICATE_ANCESTOR_JACCARD = 0.90

    def stage0_check(
        self,
        ancestors: list[ExplorationNode],
        envelope: ThematicEnvelope,
        candidate_prompt: str,
    ) -> RelationDecision | None:
        """Fast local pre-checks executed before invoking any LLM backend."""
        stripped = candidate_prompt.strip()
        anchors = self._collect_anchors(ancestors)

        # 1. Empty / under-specified / punctuation-only guard
        if len(stripped) < self.MIN_PROMPT_CHARS or not any(ch.isalnum() for ch in stripped):
            scores = RelationScores(
                causal_continuity=0.0,
                mechanistic_framing=0.0,
                domain_integrity=0.0,
                scope_discipline=0.0,
                composite=0.0,
                failed_floors=["stage0_invalid_input"],
            )
            suggestions = self._build_reformulations(
                raw_suggestions=[],
                rejection_code=RejectionCode.INVALID_INPUT,
                anchors=anchors,
                envelope=envelope,
                candidate_prompt=stripped,
            )
            return RelationDecision(
                decision=RelationDecisionKind.REJECT,
                scores=scores,
                rejection=RelationRejection(
                    rejection_code=RejectionCode.INVALID_INPUT,
                    scores=scores,
                    diagnosis=(
                        "Custom prompt is empty or too under-specified (< 4 meaningful "
                        "characters) to establish a causal mechanism within this thread."
                    ),
                    reformulation_suggestions=suggestions,
                ),
            )

        # 2. Duplicate ancestor prompt guard (Jaccard >= 0.90)
        for node in ancestors:
            sim = token_jaccard(stripped, node.canonical_prompt)
            if sim >= self.DUPLICATE_ANCESTOR_JACCARD:
                scores = RelationScores(
                    causal_continuity=1.0,
                    mechanistic_framing=0.5,
                    domain_integrity=1.0,
                    scope_discipline=0.0,
                    composite=0.0,
                    failed_floors=["stage0_duplicate_of_ancestor"],
                )
                suggestions = self._build_reformulations(
                    raw_suggestions=[
                        (
                            f"Backtrack directly to existing node {node.node_id} "
                            f"('{node.diagram_meta.title}') instead of regenerating it."
                        ),
                    ],
                    rejection_code=RejectionCode.DUPLICATE_OF_ANCESTOR,
                    anchors=anchors,
                    envelope=envelope,
                    candidate_prompt=stripped,
                )
                return RelationDecision(
                    decision=RelationDecisionKind.REJECT,
                    scores=scores,
                    rejection=RelationRejection(
                        rejection_code=RejectionCode.DUPLICATE_OF_ANCESTOR,
                        scores=scores,
                        diagnosis=(
                            f"Prompt duplicates ancestor node {node.node_id} "
                            f"(token Jaccard similarity {sim:.2f} >= 0.90). Backtrack to "
                            f"{node.node_id} or zoom into a specific sub-mechanism."
                        ),
                        reformulation_suggestions=suggestions,
                    ),
                )

        return None

    def adjudicate(
        self,
        raw: RelationGateResponse,
        ancestors: list[ExplorationNode],
        envelope: ThematicEnvelope,
        candidate_prompt: str,
    ) -> RelationDecision:
        """Deterministically adjudicate a backend's 4-factor RelationGateResponse in Python."""
        anchors = self._collect_anchors(ancestors)
        anchor_map = {a.anchor_id: a for a in anchors}

        # Drop any hallucinated anchor IDs not present in the ancestor chain.
        verified_anchors = [
            aid for aid in dict.fromkeys(raw.matched_anchor_ids) if aid in anchor_map
        ]

        c1 = raw.causal_continuity
        c2 = raw.mechanistic_framing
        c3 = raw.domain_integrity
        c4 = raw.scope_discipline
        composite = round(
            max(
                0.0,
                min(
                    1.0,
                    self.W_CAUSAL * c1
                    + self.W_MECHANISTIC * c2
                    + self.W_DOMAIN * c3
                    + self.W_SCOPE * c4,
                ),
            ),
            6,
        )

        failed_floors: list[str] = []
        if c1 < self.FLOOR_CAUSAL:
            failed_floors.append("causal_continuity")
        if not verified_anchors:
            failed_floors.append("matched_anchor_ids")
        if c2 < self.FLOOR_MECHANISTIC:
            failed_floors.append("mechanistic_framing")
        if c3 < self.FLOOR_DOMAIN:
            failed_floors.append("domain_integrity")
        if c4 < self.FLOOR_SCOPE:
            failed_floors.append("scope_discipline")

        scores = RelationScores(
            causal_continuity=c1,
            mechanistic_framing=c2,
            domain_integrity=c3,
            scope_discipline=c4,
            composite=composite,
            failed_floors=failed_floors,
        )

        # Hard veto floors in strict blueprint priority order:
        rejection_code: RejectionCode | None = None
        if c3 < self.FLOOR_DOMAIN and len(verified_anchors) == 0:
            rejection_code = RejectionCode.DOMAIN_JUMP
        elif c3 < self.FLOOR_DOMAIN and len(verified_anchors) > 0:
            rejection_code = RejectionCode.SURFACE_LEXICAL_DRIFT
        elif c1 < self.FLOOR_CAUSAL or len(verified_anchors) == 0:
            rejection_code = (
                RejectionCode.DOMAIN_JUMP if c3 < 0.65 else RejectionCode.WEAK_RELATION
            )
        elif c2 < self.FLOOR_MECHANISTIC:
            rejection_code = RejectionCode.NON_MECHANISTIC_OR_TRIVIA
        elif c4 < self.FLOOR_SCOPE:
            rejection_code = RejectionCode.SCOPE_EXPLOSION
        elif composite < self.TIER_BRIDGED_COMPOSITE:
            rejection_code = RejectionCode.WEAK_RELATION

        if rejection_code is not None:
            diagnosis = self._ensure_diagnosis(
                raw.diagnosis, rejection_code, scores, envelope
            )
            suggestions = self._build_reformulations(
                raw_suggestions=raw.reformulation_suggestions,
                rejection_code=rejection_code,
                anchors=anchors,
                envelope=envelope,
                candidate_prompt=candidate_prompt,
            )
            return RelationDecision(
                decision=RelationDecisionKind.REJECT,
                scores=scores,
                matched_anchor_ids=verified_anchors,
                rejection=RelationRejection(
                    rejection_code=rejection_code,
                    scores=scores,
                    diagnosis=diagnosis,
                    reformulation_suggestions=suggestions,
                ),
            )

        # All floors passed and composite >= 0.60
        operator = raw.operator or FollowUpOperator.MEDIATOR_MICRO_ZOOM
        anchor_labels = [anchor_map[aid].label for aid in verified_anchors[:3]]

        if composite >= self.TIER_DIRECT_COMPOSITE and c1 >= self.TIER_DIRECT_CAUSAL:
            bridge = raw.bridge_statement.strip() or (
                f"Direct {operator.value.replace('_', ' ')} extending "
                f"{', '.join(anchor_labels)} within {envelope.core_phenomenon}."
            )
            return RelationDecision(
                decision=RelationDecisionKind.ACCEPT_DIRECT,
                scores=scores,
                operator=operator,
                matched_anchor_ids=verified_anchors,
                bridge_statement=bridge,
            )

        # Adjacent causal extension -> ACCEPT_BRIDGED (explicit bridge mandatory)
        bridge = raw.bridge_statement.strip() or self._synthesize_bridge(
            anchor_labels=anchor_labels,
            operator=operator,
            envelope=envelope,
            candidate_prompt=candidate_prompt,
        )
        return RelationDecision(
            decision=RelationDecisionKind.ACCEPT_BRIDGED,
            scores=scores,
            operator=operator,
            matched_anchor_ids=verified_anchors,
            bridge_statement=bridge,
            bridged_prompt=raw.bridged_prompt.strip() if raw.bridged_prompt else None,
        )

    async def evaluate(
        self,
        backend: NeonBackend,
        session: ExplorationSession,
        candidate_prompt: str,
    ) -> RelationDecision:
        """Evaluate a custom user prompt at the active session cursor."""
        if session.cursor_node_id is None:
            raise ValueError("Cannot evaluate Relation Gate before a root node exists.")
        if session.thematic_envelope is None:
            raise ValueError("Session thematic_envelope must be initialized.")

        ancestors = ancestor_chain(session, session.cursor_node_id)
        stage0 = self.stage0_check(ancestors, session.thematic_envelope, candidate_prompt)
        if stage0 is not None:
            return stage0

        req = RelationGateRequest(
            candidate_prompt=candidate_prompt.strip(),
            thematic_envelope=session.thematic_envelope,
            ancestors=to_ancestor_summaries(ancestors),
        )
        raw = await backend.evaluate_relation(req)
        return self.adjudicate(
            raw=raw,
            ancestors=ancestors,
            envelope=session.thematic_envelope,
            candidate_prompt=candidate_prompt.strip(),
        )

    @staticmethod
    def _collect_anchors(ancestors: list[ExplorationNode]) -> list[CausalAnchor]:
        seen: set[str] = set()
        collected: list[CausalAnchor] = []
        for node in ancestors:
            for anchor in node.extracted_anchors:
                if anchor.anchor_id not in seen:
                    seen.add(anchor.anchor_id)
                    collected.append(anchor)
        return collected

    @staticmethod
    def _synthesize_bridge(
        anchor_labels: list[str],
        operator: FollowUpOperator,
        envelope: ThematicEnvelope,
        candidate_prompt: str,
    ) -> str:
        anchors_phrase = ", ".join(anchor_labels) if anchor_labels else envelope.core_phenomenon
        op_phrase = operator.value.replace("_", " ")
        return (
            f"Bridging from ancestor anchor(s) [{anchors_phrase}] via {op_phrase} to "
            f"model how {envelope.core_phenomenon} extends into: {candidate_prompt}"
        )

    @staticmethod
    def _ensure_diagnosis(
        raw_diagnosis: str,
        rejection_code: RejectionCode,
        scores: RelationScores,
        envelope: ThematicEnvelope,
    ) -> str:
        cleaned = raw_diagnosis.strip()
        if len(cleaned) >= 10:
            return cleaned
        floors = ", ".join(scores.failed_floors) or "composite_threshold"
        return (
            f"Rejected ({rejection_code.value}): failed {floors} "
            f"(composite={scores.composite:.2f}) relative to {envelope.core_phenomenon}."
        )

    @staticmethod
    def _build_reformulations(
        *,
        raw_suggestions: list[str],
        rejection_code: RejectionCode,
        anchors: list[CausalAnchor],
        envelope: ThematicEnvelope,
        candidate_prompt: str,
    ) -> list[str]:
        cleaned = [s.strip() for s in raw_suggestions if s and len(s.strip()) >= 8]
        deduped: list[str] = []
        for item in cleaned:
            if item not in deduped:
                deduped.append(item)

        if rejection_code == RejectionCode.DOMAIN_JUMP:
            snippet = candidate_prompt.strip().rstrip(".?")[:72] or "new topic"
            new_session_hint = (
                f'Start an independent exploration thread: boom drill "{snippet}"'
            )
            if not any("boom drill" in s for s in deduped):
                deduped.insert(0, new_session_hint)

        fallback_pool: list[str] = []
        for anchor in anchors[:4]:
            fallback_pool.append(
                f"How does {anchor.label} interact with an unmodeled moderator or boundary "
                f"condition inside {envelope.core_phenomenon}?"
            )
        fallback_pool.extend(
            [
                (
                    f"Which feedback loop drives transition between opposing states in "
                    f"{envelope.core_phenomenon}?"
                ),
                (
                    f"Which targeted intervention levers disrupt the primary causal pathway "
                    f"in {envelope.core_phenomenon}?"
                ),
            ]
        )

        for fb in fallback_pool:
            if len(deduped) >= 3:
                break
            if fb not in deduped:
                deduped.append(fb)

        return deduped[:3]
