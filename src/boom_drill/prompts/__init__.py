"""Prompt templates for Gemini 4 Neon (XHIGH) interactive diagram drill-down."""

from __future__ import annotations

from boom_drill.prompts.templates import (
    LUMINOUS_COMPONENT_CLASSES,
    LUMINOUS_CSS_TOKENS,
    SYSTEM_INSTRUCTION_CORE,
    build_generate_node_prompts,
    build_relation_gate_prompts,
    build_seed_expand_prompts,
)

__all__ = [
    "LUMINOUS_COMPONENT_CLASSES",
    "LUMINOUS_CSS_TOKENS",
    "SYSTEM_INSTRUCTION_CORE",
    "build_generate_node_prompts",
    "build_relation_gate_prompts",
    "build_seed_expand_prompts",
]
