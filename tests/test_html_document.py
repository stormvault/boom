"""Tests for standalone visual HTML5 document compiler and public root portal renderer."""

from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import boom_drill.html as html_pkg
from boom_drill.corpus.parser import (
    analyze_answer_anatomy,
    has_citation_artifacts,
    parse_artifact_file,
    parse_artifact_text,
)
from boom_drill.html.document import (
    CollectionSummary,
    TopicEntry,
    derive_topic_label,
    entries_from_artifacts,
    entries_from_session,
    render_artifacts_document,
    render_public_root_index,
    render_session_document,
    render_visual_document,
)
from boom_drill.html.packer import pack_portable_artifact
from boom_drill.models.domain import (
    ArtifactFlavor,
    DiagramArtifactMeta,
    DiagramTopology,
    ExplorationEdge,
    ExplorationNode,
    ExplorationSession,
    FollowUpOperator,
    FollowUpSuggestion,
    GeneratedWidgetPayload,
    InputKind,
    ThematicEnvelope,
)

PSYCHOLOGY_DIR = Path("/home/self/git/boom/psychology")
ROOT_ID = "aaf30a58e9e55b7c"
FATHER_ID = "c6a462a14546fbbd"
BIFURCATION_ID = "357e7709832db0ea"

SAMPLE_PORTABLE_ANSWER = """\
Picture two coupled regulatory oscillators competing for control of a neural circuit.

## Mechanism 1: Positive Feedback Gain

Elevated synaptic gain amplifies **tonic arousal** and narrows cognitive flexibility.

## Mechanism 2: Prefrontal Inhibitory Brake

Top-down cortical signaling stabilizes output unless chronic stress erodes the brake.

| Parameter | Low Stress | High Stress |
| --- | --- | --- |
| **Cortical Gain** | Balanced | Saturated |
| **Recovery Latency** | Fast | Delayed |

---

Use the interactive diagram below to toggle **Driver A** and **Driver B** across stress regimes.

---

Try switching **Driver A** on while turning **Driver B** off. Observe how the loop shifts state.
"""


class _DocInspector(HTMLParser):
    """Lightweight HTML5 DOM inspector for asserting sections, iframes, scripts, and CSP."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sections: list[dict[str, str]] = []
        self.iframes: list[dict[str, str]] = []
        self.links: list[dict[str, str]] = []
        self.metas: list[dict[str, str]] = []
        self.scripts: list[tuple[dict[str, str], str]] = []
        self.styles: list[tuple[dict[str, str], str]] = []
        self.all_tags: list[tuple[str, dict[str, str]]] = []
        self.tables_count = 0
        self._in_script = False
        self._script_attrs: dict[str, str] = {}
        self._script_buf: list[str] = []
        self._in_style = False
        self._style_attrs: dict[str, str] = {}
        self._style_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        amap = {k.lower(): (v or "") for k, v in attrs}
        if t == "script":
            self._in_script = True
            self._script_attrs = amap
            self._script_buf = []
            return
        if t == "style":
            self._in_style = True
            self._style_attrs = amap
            self._style_buf = []
            return
        if self._in_script or self._in_style:
            return
        self.all_tags.append((t, amap))
        if t == "section" and "data-section" in amap:
            self.sections.append(amap)
        elif t == "iframe":
            self.iframes.append(amap)
        elif t == "a":
            self.links.append(amap)
        elif t == "meta":
            self.metas.append(amap)
        elif t == "table":
            self.tables_count += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() in {"script", "style"}:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script" and self._in_script:
            self._in_script = False
            self.scripts.append((self._script_attrs, "".join(self._script_buf)))
            self._script_buf = []
        elif t == "style" and self._in_style:
            self._in_style = False
            self.styles.append((self._style_attrs, "".join(self._style_buf)))
            self._style_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._script_buf.append(data)
        elif self._in_style:
            self._style_buf.append(data)


def _inspect(html_text: str) -> _DocInspector:
    parser = _DocInspector()
    parser.feed(html_text)
    parser.close()
    return parser


def _make_portable_widget(title: str = "Stress Feedback Explorer") -> GeneratedWidgetPayload:
    return GeneratedWidgetPayload(
        title=title,
        topology=DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE,
        viewbox="0 0 680 420",
        widget_css=(
            ".card { background: var(--surface-bright); border-radius: var(--r-l); padding: 12px; }"
        ),
        widget_html=(
            '<div class="widget-container">\n'
            '  <div class="card">\n'
            '    <button type="button" class="lumi-btn" aria-pressed="true">Driver A</button>\n'
            '    <button type="button" class="lumi-btn" aria-pressed="false">Driver B</button>\n'
            '    <svg viewBox="0 0 680 420" role="img" aria-label="Loop diagram">\n'
            '      <rect x="20" y="20" width="160" height="60" fill="var(--accent-container)"/>\n'
            "    </svg>\n"
            '    <div id="live" aria-live="polite">Active</div>\n'
            "  </div>\n"
            "</div>"
        ),
        widget_js=(
            "(function () {\n"
            "  var el = document.getElementById('live');\n"
            "  if (el) el.textContent = 'Ready';\n"
            "})();"
        ),
        control_labels=["Driver A", "Driver B"],
    )


def _make_followups(prefix: str = "fu") -> list[FollowUpSuggestion]:
    return [
        FollowUpSuggestion(
            suggestion_id=f"{prefix}_1",
            title="Moderator Sweep",
            prompt="How does baseline autonomic tone moderate Driver A under sustained load?",
            operator=FollowUpOperator.MODERATOR_EXPANSION,
            anchor_ids=["tonic_arousal"],
            target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
            rationale="Expands the primary driver into a two-factor moderator grid.",
            specific_domain_value=0.9,
            causal_anchor_strength=0.85,
            diagram_suitability=0.9,
            composite_score=0.88,
        ),
        FollowUpSuggestion(
            suggestion_id=f"{prefix}_2",
            title="Behavioral Bifurcation",
            prompt=(
                "Compare how acute versus chronic overload splits recovery outcomes across arenas."
            ),
            operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
            anchor_ids=["inhibitory_brake"],
            target_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
            rationale="Contrasts acute rebound against chronic saturation.",
            specific_domain_value=0.86,
            causal_anchor_strength=0.82,
            diagram_suitability=0.88,
            composite_score=0.85,
        ),
    ]


def test_public_exports_from_html_package() -> None:
    expected = {
        "TopicEntry",
        "CollectionSummary",
        "derive_topic_label",
        "entries_from_session",
        "entries_from_artifacts",
        "render_visual_document",
        "render_session_document",
        "render_artifacts_document",
        "render_public_root_index",
    }
    assert expected.issubset(set(html_pkg.__all__))
    for name in expected:
        assert hasattr(html_pkg, name)


def test_derive_topic_label_crisp_headings() -> None:
    anatomy = analyze_answer_anatomy(SAMPLE_PORTABLE_ANSWER)

    assert (
        derive_topic_label(
            "Extrapolate on narcissism in men.",
            "Maternal Relational Patterns to Adult Male Narcissistic Presentations",
            anatomy,
        )
        == "Maternal Relational Patterns to Adult Male Narcissistic Presentations"
    )
    assert (
        derive_topic_label(
            "How does a father interact with maternal styles?",
            "Family-Triad System Simulator",
            anatomy,
        )
        == "Family-Triad System"
    )
    assert (
        derive_topic_label(
            "Compare grandiose and vulnerable narcissism.",
            "Narcissistic Ego Threat Bifurcation Diagram",
            anatomy,
        )
        == "Narcissistic Ego Threat Bifurcation"
    )

    # Generic diagram title falls back to clean prompt distillation without dangling tail words.
    distilled = derive_topic_label(
        "What are the mechanisms of dopamine reward prediction error in the formation of "
        "compulsive habits across stressful workplace and domestic environments?",
        "Interactive Visual Diagram",
        anatomy,
    )
    assert distilled.startswith("Mechanisms of dopamine reward prediction error")
    assert len(distilled) <= 78
    assert distilled.split()[-1].lower() not in {"of", "in", "the", "and", "to", "for", "with"}

    causes = derive_topic_label(
        "What causes thermal runaway in lithium-ion cells?",
        "Diagram",
        anatomy,
    )
    assert causes == "Causes of thermal runaway in lithium-ion cells"

    # Empty title and prompt fall back to first cleaned mechanism heading.
    from_heading = derive_topic_label("   ", "Interactive Visual Diagram", anatomy)
    assert from_heading == "Mechanism 1: Positive Feedback Gain"

    empty_anatomy = analyze_answer_anatomy("")
    assert derive_topic_label("", "", empty_anatomy) == "Exploration Topic"


def test_entries_from_artifacts_real_psychology_tree_and_paths(tmp_path: Path) -> None:
    assert entries_from_artifacts([]) == []

    # Feed in reverse filename order to verify canonical tree ordering is inferred.
    raw_files = sorted(PSYCHOLOGY_DIR.glob("interactive_visual_im_*.html"), reverse=True)
    assert len(raw_files) == 3
    artifacts = [parse_artifact_file(p) for p in raw_files]

    entries = entries_from_artifacts(artifacts, base_dir=PSYCHOLOGY_DIR)
    assert [e.node_id for e in entries] == [ROOT_ID, FATHER_ID, BIFURCATION_ID]
    assert [e.depth for e in entries] == [0, 1, 1]
    assert entries[0].parent_id is None
    assert entries[1].parent_id == ROOT_ID
    assert entries[2].parent_id == ROOT_ID
    assert entries[1].operator == FollowUpOperator.MODERATOR_EXPANSION
    assert entries[2].operator == FollowUpOperator.PHENOTYPE_BIFURCATION
    assert entries[1].bridge_statement
    assert entries[2].bridge_statement
    assert all(e.domain == "Developmental & Clinical Psychology" for e in entries)
    assert all(e.diagram_rel_href == f"./interactive_visual_im_{e.node_id}.html" for e in entries)
    assert all(e.diagram_raw_html and "<!DOCTYPE html>" in e.diagram_raw_html for e in entries)

    # Separate output directory WITHOUT copied files computes working relative paths.
    separate_dir = tmp_path / "external_site"
    separate_dir.mkdir()
    rel_entries = entries_from_artifacts(artifacts, base_dir=separate_dir)
    for entry in rel_entries:
        assert entry.diagram_rel_href is not None
        assert entry.diagram_rel_href.startswith("../")
        resolved = (separate_dir / entry.diagram_rel_href).resolve()
        assert resolved.is_file()
        assert resolved.name == entry.diagram_filename

    # Separate output directory WITH copied files resolves directly to `./interactive_visual_*`.
    copied_dir = tmp_path / "copied_site"
    copied_dir.mkdir()
    for src in raw_files:
        shutil.copy2(src, copied_dir / src.name)
    copied_entries = entries_from_artifacts(artifacts, base_dir=copied_dir)
    assert all(
        e.diagram_rel_href == f"./interactive_visual_im_{e.node_id}.html" for e in copied_entries
    )

    # Explicit root override and invalid root error.
    re_rooted = entries_from_artifacts(artifacts, root_node_id=FATHER_ID)
    assert re_rooted[0].node_id == FATHER_ID
    assert re_rooted[0].depth == 0
    assert re_rooted[0].parent_id is None
    with pytest.raises(ValueError, match="not found"):
        entries_from_artifacts(artifacts, root_node_id="0000000000000000")


def test_entries_from_session_dfs_tree_order_and_raw_html(tmp_path: Path) -> None:
    t0 = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    ids = {
        "root": "1111111111111111",
        "child_a": "2222222222222222",
        "grandchild_a1": "3333333333333333",
        "child_b": "4444444444444444",
    }

    def _build_node(
        key: str,
        parent_key: str | None,
        depth: int,
        offset_min: int,
        title: str,
        prompt: str,
    ) -> ExplorationNode:
        nid = ids[key]
        fname = f"interactive_visual_im_{nid}.html"
        html_text = pack_portable_artifact(
            nid,
            prompt,
            SAMPLE_PORTABLE_ANSWER,
            _make_portable_widget(title=title),
        )
        fpath = tmp_path / fname
        fpath.write_text(html_text, encoding="utf-8")
        parsed = parse_artifact_text(html_text, filename=fname, source_path=fpath)
        return ExplorationNode(
            node_id=nid,
            parent_id=ids[parent_key] if parent_key else None,
            depth=depth,
            input_kind=(
                InputKind.ROOT_PROMPT if parent_key is None else InputKind.SUGGESTED_FOLLOWUP
            ),
            raw_user_input=prompt,
            canonical_prompt=prompt,
            answer_markdown=parsed.answer_markdown,
            answer_anatomy=parsed.answer_anatomy,
            diagram_meta=DiagramArtifactMeta(
                node_id=nid,
                filename=fname,
                artifact_path=str(fpath),
                sha256=parsed.sha256,
                flavor=parsed.flavor,
                title=parsed.title,
                topology=parsed.topology,
                viewbox=parsed.viewbox,
                control_labels=parsed.control_labels,
                byte_size=parsed.byte_size,
            ),
            followups=_make_followups(key),
            created_at=t0 + timedelta(minutes=offset_min),
        )

    # Insert in scrambled dict order to prove DFS tree ordering is enforced.
    nodes = {
        ids["child_b"]: _build_node(
            "child_b",
            "root",
            1,
            3,
            "Cortical Brake Comparator",
            "Compare acute vs chronic cortical brake degradation.",
        ),
        ids["grandchild_a1"]: _build_node(
            "grandchild_a1",
            "child_a",
            2,
            2,
            "Synaptic Gain Micro-Loop",
            "Zoom into how synaptic gain alters recovery latency.",
        ),
        ids["root"]: _build_node(
            "root",
            None,
            0,
            0,
            "Autonomic Stress Dynamics",
            "How do arousal gain and cortical inhibition shape stress recovery?",
        ),
        ids["child_a"]: _build_node(
            "child_a",
            "root",
            1,
            1,
            "Arousal Moderator Triad",
            "How does baseline tone moderate tonic arousal under stress?",
        ),
    }

    session = ExplorationSession(
        session_id="aaaaaaaaaaaaaaaa",
        thematic_envelope=ThematicEnvelope(
            domain="Systems Neuroscience",
            core_phenomenon="Coupled autonomic stress regulation",
            key_constructs=["tonic arousal", "inhibitory brake"],
            seed_word="stress",
        ),
        root_node_id=ids["root"],
        cursor_node_id=ids["child_b"],
        nodes=nodes,
        edges=[
            ExplorationEdge(
                source_id=ids["root"],
                target_id=ids["child_a"],
                operator=FollowUpOperator.MODERATOR_EXPANSION,
                bridge_statement="Expands tonic arousal into a moderator grid.",
            ),
            ExplorationEdge(
                source_id=ids["child_a"],
                target_id=ids["grandchild_a1"],
                operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                bridge_statement="Zooms into synaptic gain mediation.",
            ),
            ExplorationEdge(
                source_id=ids["root"],
                target_id=ids["child_b"],
                operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
                bridge_statement="Splits acute rebound from chronic saturation.",
            ),
        ],
        created_at=t0,
        updated_at=t0 + timedelta(minutes=3),
    )

    linked_entries = entries_from_session(session, base_dir=tmp_path, load_raw_html=False)
    assert [e.node_id for e in linked_entries] == [
        ids["root"],
        ids["child_a"],
        ids["grandchild_a1"],
        ids["child_b"],
    ]
    assert [e.depth for e in linked_entries] == [0, 1, 2, 1]
    assert all(e.diagram_raw_html is None for e in linked_entries)
    assert all(
        e.diagram_rel_href == f"./interactive_visual_im_{e.node_id}.html" for e in linked_entries
    )
    assert linked_entries[1].operator == FollowUpOperator.MODERATOR_EXPANSION
    assert linked_entries[1].bridge_statement == "Expands tonic arousal into a moderator grid."
    assert len(linked_entries[0].followups) == 2

    srcdoc_entries = entries_from_session(session, base_dir=tmp_path, load_raw_html=True)
    for entry in srcdoc_entries:
        assert entry.diagram_raw_html is not None
        assert entry.diagram_raw_html.startswith("<!DOCTYPE html>")
        assert "<!-- Prompt:" not in entry.diagram_raw_html
        assert 'data-boom-flavor="portable_v1"' in entry.diagram_raw_html


def test_render_artifacts_document_psychology_linked_and_srcdoc() -> None:
    artifacts = [
        parse_artifact_file(p)
        for p in sorted(PSYCHOLOGY_DIR.glob("interactive_visual_im_*.html"))
    ]
    assert len(artifacts) == 3

    linked_html = render_artifacts_document(
        artifacts,
        base_dir=PSYCHOLOGY_DIR,
        embed_mode="linked",
        offline_html=False,
    )
    linked_dom = _inspect(linked_html)

    # Explicit 4 visual sections in order
    assert [s["id"] for s in linked_dom.sections] == [
        "section-topics",
        "section-prompts",
        "section-answers",
        "section-diagrams",
    ]
    assert [s["data-section"] for s in linked_dom.sections] == [
        "topics",
        "prompts",
        "answers",
        "diagrams",
    ]
    assert "1. Topics of the Prompts" in linked_html
    assert "2. Prompts" in linked_html
    assert "3. Answers" in linked_html
    assert "4. Diagrams" in linked_html

    # All 3 psychology nodes represented in prompts, answers, and diagrams
    for nid in (ROOT_ID, FATHER_ID, BIFURCATION_ID):
        assert f'id="prompt-{nid}"' in linked_html
        assert f'id="answer-{nid}"' in linked_html
        assert f'id="diagram-{nid}"' in linked_html

    # Markdown table & prose rendered cleanly with zero raw ** or citation remnants
    assert linked_dom.tables_count >= 1
    assert "<strong>Grandiose (Overt) Narcissism</strong>" in linked_html or (
        "<th>Grandiose (Overt) Narcissism</th>" in linked_html
    )
    main_markup = linked_html.split("<main", 1)[1].split("</main>", 1)[0]
    assert not re.search(r"\*\*[^*]+\*\*", main_markup)
    assert has_citation_artifacts(main_markup) == []

    # Linked iframes reference relative diagram parts + direct part links exist
    assert len(linked_dom.iframes) == 3
    iframe_srcs = [frame.get("src") for frame in linked_dom.iframes]
    assert iframe_srcs == [
        f"./interactive_visual_im_{ROOT_ID}.html",
        f"./interactive_visual_im_{FATHER_ID}.html",
        f"./interactive_visual_im_{BIFURCATION_ID}.html",
    ]
    assert all("srcdoc" not in frame for frame in linked_dom.iframes)
    assert all("diagram-frame" in frame.get("class", "") for frame in linked_dom.iframes)
    hrefs = {link.get("href") for link in linked_dom.links}
    for src in iframe_srcs:
        assert src in hrefs

    # CSP, Luminous tokens, theme/resize interop, and zero .innerHTML
    csp_metas = [
        m["content"]
        for m in linked_dom.metas
        if m.get("http-equiv", "").lower() == "content-security-policy"
    ]
    assert len(csp_metas) == 1
    assert "default-src 'none'" in csp_metas[0]
    assert "frame-src 'self'" in csp_metas[0]
    assert "fonts.googleapis.com" in csp_metas[0]

    assert len(linked_dom.styles) == 1
    css_body = linked_dom.styles[0][1]
    assert ':root[data-theme="dark"]' in css_body
    assert "@media (prefers-color-scheme: dark)" in css_body
    assert "fonts.googleapis.com" in css_body

    assert len(linked_dom.scripts) == 1
    js_body = linked_dom.scripts[0][1]
    assert "widget-resize" in js_body
    assert "APPLY_THEME" in js_body
    assert "set-theme" in js_body
    assert "event.source" in js_body
    for forbidden in (".innerHTML", ".outerHTML", "insertAdjacentHTML", "document.write"):
        assert forbidden not in js_body

    # Srcdoc self-contained mode + offline_html=True
    srcdoc_html = render_artifacts_document(
        artifacts,
        base_dir=PSYCHOLOGY_DIR,
        embed_mode="srcdoc",
        offline_html=True,
    )
    srcdoc_dom = _inspect(srcdoc_html)
    assert len(srcdoc_dom.iframes) == 3
    for frame, nid in zip(srcdoc_dom.iframes, (ROOT_ID, FATHER_ID, BIFURCATION_ID), strict=True):
        assert "src" not in frame
        assert frame.get("data-node-id") == nid
        embedded = frame.get("srcdoc", "")
        assert "<!DOCTYPE html>" in embedded
        assert "widget-container" in embedded
        assert "widget-resize" in embedded
        assert "APPLY_THEME" in embedded

    assert "fonts.googleapis.com" not in srcdoc_dom.styles[0][1]
    offline_csp = [
        m["content"]
        for m in srcdoc_dom.metas
        if m.get("http-equiv", "").lower() == "content-security-policy"
    ][0]
    assert "fonts.googleapis.com" not in offline_csp
    assert "fonts.gstatic.com" not in offline_csp


def test_render_session_document_portable_v1_linked_and_srcdoc(tmp_path: Path) -> None:
    t0 = datetime(2026, 12, 22, 14, 0, tzinfo=UTC)
    node_id = "abcdef0123456789"
    fname = f"interactive_visual_im_{node_id}.html"
    prompt = "How do coupled feedback oscillators shift between stable and runaway regimes?"
    packed = pack_portable_artifact(
        node_id,
        prompt,
        SAMPLE_PORTABLE_ANSWER,
        _make_portable_widget(title="Coupled Oscillator Loop Explorer"),
        offline_html=True,
    )
    artifact_path = tmp_path / fname
    artifact_path.write_text(packed, encoding="utf-8")
    parsed = parse_artifact_text(packed, filename=fname, source_path=artifact_path)

    node = ExplorationNode(
        node_id=node_id,
        parent_id=None,
        depth=0,
        input_kind=InputKind.SINGLE_WORD_SEED,
        raw_user_input="oscillation",
        canonical_prompt=prompt,
        answer_markdown=parsed.answer_markdown,
        answer_anatomy=parsed.answer_anatomy,
        diagram_meta=DiagramArtifactMeta(
            node_id=node_id,
            filename=fname,
            artifact_path=str(artifact_path),
            sha256=parsed.sha256,
            flavor=ArtifactFlavor.PORTABLE_V1,
            title=parsed.title,
            topology=parsed.topology,
            viewbox=parsed.viewbox,
            control_labels=parsed.control_labels,
            byte_size=parsed.byte_size,
        ),
        followups=_make_followups("osc"),
        created_at=t0,
    )
    session = ExplorationSession(
        session_id="fedcba9876543210",
        thematic_envelope=ThematicEnvelope(
            domain="Dynamical Systems",
            core_phenomenon="Feedback oscillator stability",
            seed_word="oscillation",
        ),
        root_node_id=node_id,
        cursor_node_id=node_id,
        nodes={node_id: node},
        edges=[],
        created_at=t0,
        updated_at=t0,
    )

    linked = render_session_document(session, base_dir=tmp_path, embed_mode="linked")
    linked_dom = _inspect(linked)
    assert "Seed: oscillation" in linked
    assert "Dynamical Systems" in linked
    assert "Moderator Sweep" in linked
    assert linked_dom.tables_count == 1
    assert len(linked_dom.iframes) == 1
    assert linked_dom.iframes[0]["src"] == f"./{fname}"
    assert linked_dom.iframes[0]["data-flavor"] == "portable_v1"

    bundled = render_session_document(session, base_dir=tmp_path, embed_mode="srcdoc")
    bundled_dom = _inspect(bundled)
    assert len(bundled_dom.iframes) == 1
    assert "src" not in bundled_dom.iframes[0]
    embedded = bundled_dom.iframes[0]["srcdoc"]
    assert 'id="boom-theme-init"' in embedded
    assert "window.pageVault" in embedded or "pageVault" in embedded
    assert "APPLY_THEME" in embedded
    assert "widget-resize" in embedded


def test_security_xss_markdown_and_srcdoc_attribute_breakout() -> None:
    evil_md = (
        'Intro with <script>alert("xss")</script> and <img src=x onerror=alert(1)>.\n\n'
        "Link attempt: [click me](javascript:alert(1)).\n\n"
        "---\n\n"
        'Bridge with <svg onload="alert(2)"> and **bold**.\n\n'
        "---\n\n"
        'Callout with <iframe src="https://evil.example"></iframe>.'
    )
    evil_raw_html = (
        '<!DOCTYPE html><html><body><div title=\'a"b\'>'
        '"><script>alert("breakout")</script></div></body></html>'
    )
    entry = TopicEntry(
        node_id="0123456789abcdef",
        parent_id=None,
        depth=0,
        topic='<script>alert("topic")</script>',
        domain='<b>Domain</b>',
        prompt='<img src=x onerror=alert("prompt")>',
        answer_markdown=evil_md,
        answer_anatomy=analyze_answer_anatomy(evil_md),
        diagram_filename="interactive_visual_im_0123456789abcdef.html",
        diagram_title='Title "with" <script>x</script>',
        topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
        flavor=ArtifactFlavor.PORTABLE_V1,
        bridge_statement='<script>alert("bridge")</script>',
        diagram_rel_href="javascript:alert(1)",
        diagram_raw_html=evil_raw_html,
    )

    linked_doc = render_visual_document([entry], embed_mode="linked")
    linked_dom = _inspect(linked_doc)
    assert len(linked_dom.scripts) == 1  # Only our single runtime script exists
    assert len(linked_dom.iframes) == 1  # Raw <iframe> in Markdown callout was escaped
    assert not any(tag in {"img", "svg"} for tag, _ in linked_dom.all_tags)
    assert not any(
        attr.startswith("on") for _, attrs in linked_dom.all_tags for attr in attrs
    )
    assert "<script>alert(" not in linked_doc
    assert "<img " not in linked_doc
    assert "<svg " not in linked_doc
    assert 'href="javascript:' not in linked_doc
    assert 'src="javascript:' not in linked_doc
    assert "&lt;script&gt;" in linked_doc
    assert "&lt;img src=x onerror=alert(1)&gt;" in linked_doc

    srcdoc_doc = render_visual_document([entry], embed_mode="srcdoc")
    srcdoc_dom = _inspect(srcdoc_doc)
    assert len(srcdoc_dom.scripts) == 1  # Zero attribute breakout into outer script tags
    assert len(srcdoc_dom.iframes) == 1
    # Decoded srcdoc matches the original raw HTML losslessly
    assert srcdoc_dom.iframes[0]["srcdoc"] == evil_raw_html


def test_empty_entries_and_invalid_embed_mode_errors() -> None:
    empty_doc = render_visual_document([])
    empty_dom = _inspect(empty_doc)
    assert [s["id"] for s in empty_dom.sections] == [
        "section-topics",
        "section-prompts",
        "section-answers",
        "section-diagrams",
    ]
    assert len(empty_dom.iframes) == 0

    entry_no_raw = TopicEntry(
        node_id="0123456789abcdef",
        parent_id=None,
        depth=0,
        topic="Sample Topic",
        domain="Sample Domain",
        prompt="How does X affect Y?",
        answer_markdown="Simple answer.",
        answer_anatomy=analyze_answer_anatomy("Simple answer."),
        diagram_filename="interactive_visual_im_0123456789abcdef.html",
        diagram_title="Sample Diagram",
        topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
        flavor=ArtifactFlavor.PORTABLE_V1,
        diagram_rel_href="./interactive_visual_im_0123456789abcdef.html",
        diagram_raw_html=None,
    )
    with pytest.raises(ValueError, match="diagram_raw_html"):
        render_visual_document([entry_no_raw], embed_mode="srcdoc")

    bad_mode: Any = "invalid"
    with pytest.raises(ValueError, match="Unsupported embed_mode"):
        render_visual_document([entry_no_raw], embed_mode=bad_mode)


def test_render_public_root_index_portal() -> None:
    with pytest.raises(ValidationError):
        CollectionSummary(
            slug="bad",
            title="Bad",
            domain="Test",
            href="./bad/index.html",
            prompt_count=-1,
            diagram_count=0,
        )

    collections = [
        CollectionSummary(
            slug="psychology",
            title="Maternal & Family-Triad Narcissism",
            domain="Developmental & Clinical Psychology",
            href="./psychology/index.html",
            topics=[
                "Maternal Relational Patterns to Adult Male Narcissistic Presentations",
                "Family-Triad System",
                "Narcissistic Ego Threat Bifurcation",
            ],
            prompt_count=3,
            diagram_count=3,
            root_prompt=(
                "Extrapolate on the potential and/or known reasons narcissism is developed "
                "in men because of their mothers' characteristics."
            ),
        ),
        CollectionSummary(
            slug="xss-check",
            title='<script>alert("xss")</script>',
            domain="Security",
            href="javascript:alert(1)",
            topics=["<b>Safe Topic</b>"],
            prompt_count=1,
            diagram_count=1,
            root_prompt='<img src=x onerror=alert(1)>',
        ),
    ]

    portal_html = render_public_root_index(
        collections,
        site_title="HTML Boom — Visual Explorations",
        base_url="https://oss.stormvault.net/boom/",
        offline_html=False,
    )
    dom = _inspect(portal_html)

    assert "HTML Boom — Visual Explorations" in portal_html
    assert "https://oss.stormvault.net/boom/" in portal_html
    assert "Maternal &amp; Family-Triad Narcissism" in portal_html
    assert "./psychology/index.html" in {link.get("href") for link in dom.links}
    assert "3 prompts" in portal_html
    assert "3 diagrams" in portal_html
    assert "Family-Triad System" in portal_html

    # Security & hygiene checks
    assert len(dom.scripts) == 1
    assert not any(tag in {"img", "svg", "iframe"} for tag, _ in dom.all_tags)
    assert not any(attr.startswith("on") for _, attrs in dom.all_tags for attr in attrs)
    assert "<script>alert(" not in portal_html
    assert "<img " not in portal_html
    assert 'href="javascript:' not in portal_html
    assert "&lt;img src=x onerror=alert(1)&gt;" in portal_html
    for forbidden in (".innerHTML", ".outerHTML", "insertAdjacentHTML", "document.write"):
        assert forbidden not in dom.scripts[0][1]

    csp = [
        m["content"]
        for m in dom.metas
        if m.get("http-equiv", "").lower() == "content-security-policy"
    ][0]
    assert "default-src 'none'" in csp
    assert "frame-src 'none'" in csp

    css = dom.styles[0][1]
    assert ':root[data-theme="dark"]' in css
    assert "@media (prefers-color-scheme: dark)" in css

    # Offline mode omits Google Fonts; empty list renders cleanly.
    empty_offline = render_public_root_index([], offline_html=True)
    empty_dom = _inspect(empty_offline)
    assert "fonts.googleapis.com" not in empty_dom.styles[0][1]
    assert "No collections have been published" in empty_offline
