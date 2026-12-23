"""Core drill-down engine exports (seed detection, Relation Gate, ranker, orchestrator)."""

from __future__ import annotations

from boom_drill.engine.followup_ranker import (
    rank_and_select_followups,
    token_jaccard,
    tokenize_text,
)
from boom_drill.engine.orchestrator import DrillDownEngine, DrillStepResult
from boom_drill.engine.relation_gate import RelationGate
from boom_drill.engine.seed import clean_seed_input, is_single_word_seed

__all__ = [
    "DrillDownEngine",
    "DrillStepResult",
    "RelationGate",
    "clean_seed_input",
    "is_single_word_seed",
    "rank_and_select_followups",
    "token_jaccard",
    "tokenize_text",
]
