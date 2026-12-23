"""Tests for corpus parser, comment safety, citation cleanup, and live psychology/ corpus."""

from __future__ import annotations

from pathlib import Path

import pytest

from boom_drill.corpus.parser import (
    analyze_answer_anatomy,
    artifact_filename,
    clean_citation_artifacts,
    generate_node_id,
    has_citation_artifacts,
    parse_artifact_file,
    parse_artifact_text,
    sanitize_comment_body,
)
from boom_drill.models.domain import ArtifactFlavor, DiagramTopology

PSYCHOLOGY_DIR = Path("/home/self/git/boom/psychology")


def test_parse_real_root_psychology_artifact() -> None:
    path = PSYCHOLOGY_DIR / "interactive_visual_im_aaf30a58e9e55b7c.html"
    parsed = parse_artifact_file(path)

    assert parsed.node_id == "aaf30a58e9e55b7c"
    assert parsed.filename == "interactive_visual_im_aaf30a58e9e55b7c.html"
    assert parsed.byte_size == 205785
    assert parsed.flavor == ArtifactFlavor.LEGACY_LUMINOUS
    assert parsed.topology == DiagramTopology.WEIGHTED_CAUSAL_DAG
    assert parsed.viewbox == "0 0 680 468"
    assert parsed.title == "Maternal Relational Patterns to Adult Male Narcissistic Presentations"
    assert parsed.prompt == (
        "Extrapolate on the potential and/or known reasons narcissism is developed "
        "in men because of their mothers' characteristics."
    )
    assert parsed.answer_anatomy.opening_vignette.startswith("Picture a nine-year-old boy")
    assert len(parsed.answer_anatomy.mechanism_headings) >= 7
    assert "The Five Maternal Pathways" in parsed.answer_anatomy.mechanism_headings
    assert "interactive pathway explorer" in parsed.answer_anatomy.diagram_intro_bridge
    assert "Try toggling" in parsed.answer_anatomy.guided_interaction_callout
    assert "The Pedestal & The Ice" in parsed.answer_anatomy.bold_ui_labels
    assert "Overprotection" in parsed.answer_anatomy.bold_ui_labels
    assert "Coldness" in parsed.answer_anatomy.bold_ui_labels
    assert "The Pedestal & The Ice" in parsed.control_labels
    assert "Overprotection & Control" in parsed.control_labels
    assert parsed.html_body_after_comments.startswith("<!DOCTYPE html>")


def test_parse_real_child_a_father_triad_artifact() -> None:
    path = PSYCHOLOGY_DIR / "interactive_visual_im_c6a462a14546fbbd.html"
    parsed = parse_artifact_file(path)

    assert parsed.node_id == "c6a462a14546fbbd"
    assert parsed.byte_size == 203866
    assert parsed.flavor == ArtifactFlavor.LEGACY_LUMINOUS
    assert parsed.topology == DiagramTopology.SYSTEMIC_INTERACTION_TRIAD
    assert parsed.viewbox == "0 0 660 348"
    assert parsed.title == "Family-Triad System Simulator"
    assert parsed.prompt == (
        "How does a father's presence, absence, passivity, or own narcissism interact "
        "with maternal parenting styles in shaping narcissism in sons?"
    )
    assert parsed.answer_anatomy.opening_vignette.startswith("Picture a ten-year-old boy")
    assert len(parsed.answer_anatomy.mechanism_headings) == 4
    assert "Use this diagram to explore" in parsed.answer_anatomy.diagram_intro_bridge
    assert "Switch the Father stance" in parsed.answer_anatomy.guided_interaction_callout
    assert set(parsed.answer_anatomy.bold_ui_labels) >= {
        "Absent / Passive Enabler",
        "Engaged & Grounded",
        "Cold & Conditional",
        "Overvaluing",
    }
    assert "Absent / Passive Enabler" in parsed.control_labels
    assert "Engaged & Grounded" in parsed.control_labels


def test_parse_real_child_b_bifurcation_artifact() -> None:
    path = PSYCHOLOGY_DIR / "interactive_visual_im_357e7709832db0ea.html"
    parsed = parse_artifact_file(path)

    assert parsed.node_id == "357e7709832db0ea"
    assert parsed.byte_size == 200561
    assert parsed.flavor == ArtifactFlavor.LEGACY_LUMINOUS
    assert parsed.topology == DiagramTopology.DUAL_BRANCH_BIFURCATION
    assert parsed.viewbox == "0 0 680 676"
    assert parsed.title == "Narcissistic Ego Threat Bifurcation Diagram"
    assert parsed.prompt == (
        "Compare how grandiose narcissism and vulnerable (covert) narcissism show up "
        "differently in men's romantic and workplace relationships."
    )
    assert parsed.answer_anatomy.opening_vignette.startswith("Watch two men walk out")
    assert "Side-by-Side Behavioral Breakdown" in parsed.answer_anatomy.mechanism_headings
    # Markdown table divider `| --- |` must stay inside prose_before_diagram
    assert "| Dimension | Grandiose (Overt) Narcissism |" in (
        parsed.answer_anatomy.prose_before_diagram
    )
    assert "Explore how the exact same ego threat" in parsed.answer_anatomy.diagram_intro_bridge
    assert "Notice the asymmetry" in parsed.answer_anatomy.guided_interaction_callout
    assert parsed.answer_anatomy.bold_ui_labels == ["Romantic", "Workplace"]
    assert "Romantic" in parsed.control_labels
    assert "Workplace" in parsed.control_labels


def test_sanitize_comment_body_safety_and_markdown_preservation() -> None:
    raw = (
        "--> leading arrow\n"
        "Stage A --> Stage B and stop --!> now.\n"
        "Chained ---> arrow.\n\n"
        "| Col1 | Col2 |\n"
        "| --- | --- |\n"
        "| A | B |\n\n"
        "---\n\n"
        "Footer <!-"
    )
    safe = sanitize_comment_body(raw)
    assert "-->" not in safe
    assert "--!>" not in safe
    assert not safe.startswith(">")
    assert not safe.startswith("->")
    assert not safe.endswith("<!-")
    assert "Stage A \u2192 Stage B" in safe
    assert "\u2014!>" in safe
    assert "| --- | --- |" in safe
    assert "\n---\n" in safe


def test_clean_citation_artifacts_on_real_corpus_and_preserves_inline_code() -> None:
    root = parse_artifact_file(PSYCHOLOGY_DIR / "interactive_visual_im_aaf30a58e9e55b7c.html")
    child_a = parse_artifact_file(PSYCHOLOGY_DIR / "interactive_visual_im_c6a462a14546fbbd.html")
    child_b = parse_artifact_file(PSYCHOLOGY_DIR / "interactive_visual_im_357e7709832db0ea.html")

    assert len(has_citation_artifacts(root.answer_markdown)) >= 10
    assert len(has_citation_artifacts(child_a.answer_markdown)) == 3
    assert has_citation_artifacts(child_b.answer_markdown) == []

    cleaned_root = clean_citation_artifacts(root.answer_markdown)
    cleaned_child_a = clean_citation_artifacts(child_a.answer_markdown)
    assert has_citation_artifacts(cleaned_root) == []
    assert has_citation_artifacts(cleaned_child_a) == []
    assert "vulnerable narcissistic traits." in cleaned_root
    assert "registers as exposure." in cleaned_root
    assert "simply being human." in cleaned_root
    assert "the way his mother did." in cleaned_child_a

    # Valid inline code and fenced code blocks must remain intact
    md_with_code = (
        "Persist state under `viz.state` via `window.pageVault`.\n\n"
        "```python\nx = '`, `'  # literal inside fence\n```\n"
    )
    assert has_citation_artifacts(md_with_code) == []
    assert clean_citation_artifacts(md_with_code) == md_with_code


def test_id_generation_filename_and_malformed_header() -> None:
    rand_id = generate_node_id()
    assert len(rand_id) == 16
    assert artifact_filename(rand_id) == f"interactive_visual_im_{rand_id}.html"

    det_1 = generate_node_id("seed-alpha")
    det_2 = generate_node_id("seed-alpha")
    assert det_1 == det_2

    with pytest.raises(ValueError, match="Invalid 16-hex node_id"):
        artifact_filename("INVALID")

    with pytest.raises(ValueError, match="missing valid leading"):
        parse_artifact_text("<!DOCTYPE html><html></html>", filename="bad.html")

    anatomy = analyze_answer_anatomy("Single paragraph with no headings or rules.")
    assert anatomy.opening_vignette == "Single paragraph with no headings or rules."
    assert anatomy.diagram_intro_bridge == ""
