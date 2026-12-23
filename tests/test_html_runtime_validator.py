"""Tests for Portable Luminous Runtime, HTML packer, and all 13 ArtifactValidator checks."""

from __future__ import annotations

from pathlib import Path

from boom_drill.corpus.parser import parse_artifact_text
from boom_drill.html.packer import pack_portable_artifact
from boom_drill.html.runtime import (
    LUMI_CLASS_NAMES,
    LUMI_TOKEN_NAMES,
    build_csp_content,
    build_page_vault_js,
    build_portable_css,
    build_theme_init_js,
    render_portable_body_runtime,
    render_portable_head_runtime,
)
from boom_drill.html.validator import validate_artifact_html
from boom_drill.models.domain import ArtifactFlavor, DiagramTopology, GeneratedWidgetPayload

PSYCHOLOGY_DIR = Path("/home/self/git/boom/psychology")

SAMPLE_ANSWER = """\
Picture two interlocking feedback loops pulling a system out of equilibrium.

## Mechanism One: Positive Feedback Amplification

Elevated signaling triggers **adaptive drift** across adjacent pathways.

## Mechanism Two: Inhibitory Buffering

Counter-regulatory buffers dampen runaway excursions when active.

---

Use the interactive explorer below to toggle **Driver A** and **Driver B** and inspect propagation.

---

Try activating **Driver A** alongside **Driver B**. Notice how the focal mediator shifts states.
"""


def _make_widget(
    *,
    widget_css: str | None = None,
    widget_html: str | None = None,
    widget_js: str | None = None,
) -> GeneratedWidgetPayload:
    if widget_css is None:
        widget_css = (
            "@keyframes flowDash { to { stroke-dashoffset: -12; } }\n"
            "@media (prefers-reduced-motion: reduce) { .edge { animation: none; } }\n"
            ".diagram-card { background: var(--surface-bright); "
            "border-radius: var(--r-container); }"
        )
    if widget_html is None:
        widget_html = (
            '<div class="widget-container">\n'
            '  <div class="controls" role="group" aria-label="Drivers">\n'
            '    <button type="button" class="lumi-btn" aria-pressed="true">Driver A</button>\n'
            '    <button type="button" class="lumi-btn" aria-pressed="false">Driver B</button>\n'
            "  </div>\n"
            '  <div class="diagram-card">\n'
            '    <svg viewBox="0 0 680 468" role="img" aria-label="Causal flow">\n'
            '      <defs><marker id="lumi-caret" viewBox="0 0 10 10"></marker></defs>\n'
            '      <path class="edge" d="M 10 20 L 200 20" stroke="var(--primary)" '
            'fill="none" marker-end="url(#lumi-caret)"></path>\n'
            '      <rect x="20" y="20" width="120" height="48" fill="var(--surface-container)" '
            'stroke="var(--outline)"></rect>\n'
            "    </svg>\n"
            "  </div>\n"
            '  <div id="detail" aria-live="polite" class="lumi-body-s">Ready.</div>\n'
            "</div>"
        )
    if widget_js is None:
        widget_js = (
            "(function () {\n"
            "  const state = { a: true, b: false };\n"
            "  const detail = document.getElementById('detail');\n"
            "  function render() { if (detail) detail.textContent = JSON.stringify(state); }\n"
            "  window.pageVault.ready.then(function () {\n"
            "    const saved = window.pageVault.load('viz.state');\n"
            "    if (saved) Object.assign(state, saved);\n"
            "    render();\n"
            "  });\n"
            "  window.pageVault.save('viz.state', state);\n"
            "})();"
        )
    return GeneratedWidgetPayload(
        title="Feedback Loop Explorer",
        topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
        viewbox="0 0 680 468",
        widget_css=widget_css,
        widget_html=widget_html,
        widget_js=widget_js,
        control_labels=["Driver A", "Driver B"],
    )


def test_portable_runtime_completeness_and_compact_size() -> None:
    head_rt = render_portable_head_runtime(offline_html=False)
    body_rt = render_portable_body_runtime(include_slider_normalizer=False)
    total_bytes = len((head_rt + body_rt).encode("utf-8"))
    # Lean ~12 KB runtime vs 154.5 KB legacy host boilerplate
    assert 6_000 <= total_bytes <= 18_000

    css_online = build_portable_css(offline_html=False)
    css_offline = build_portable_css(offline_html=True)

    for token in LUMI_TOKEN_NAMES:
        assert token in css_online, f"Missing token {token}"
        assert token in css_offline, f"Missing offline token {token}"
    for cls in LUMI_CLASS_NAMES:
        assert cls in css_online, f"Missing class {cls}"

    assert ':root[data-theme="dark"]' in css_online
    assert "@media (prefers-color-scheme: dark)" in css_online
    assert "@media (forced-colors: active)" in css_online
    assert "svg text { stroke: none; paint-order: fill; }" in css_online
    assert "html:not(.is-embedded)" in css_online
    assert "html.is-embedded" in css_online

    assert "fonts.googleapis.com" in css_online
    assert "fonts.googleapis.com" not in css_offline
    assert "fonts.googleapis.com" in build_csp_content(offline_html=False)
    assert "fonts.gstatic.com" in build_csp_content(offline_html=False)
    assert "fonts.googleapis.com" not in build_csp_content(offline_html=True)
    assert "fonts.gstatic.com" not in build_csp_content(offline_html=True)

    theme_js = build_theme_init_js()
    assert "is-embedded" in theme_js
    assert "APPLY_THEME" in theme_js
    assert "widget-resize" in theme_js
    assert "ResizeObserver" in theme_js

    vault_js = build_page_vault_js()
    assert "pageVault" in vault_js
    assert "65536" in vault_js
    assert "isTrusted" in vault_js
    assert "localStorage" in vault_js
    assert "WIDGET_STATE_UPDATE" in vault_js
    assert "RESTORE_STATE" in vault_js


def test_pack_portable_artifact_roundtrip_and_slider_conditional() -> None:
    node_id = "0123456789abcdef"
    html_text = pack_portable_artifact(
        node_id,
        "How does Driver A --> Driver B interact?",
        SAMPLE_ANSWER + "\nExtra remnant `, `.",
        _make_widget(),
        offline_html=True,
    )
    assert 'id="boom-slider-normalizer"' not in html_text
    assert "fonts.googleapis.com" not in html_text

    parsed = parse_artifact_text(html_text, filename=f"interactive_visual_im_{node_id}.html")
    assert parsed.node_id == node_id
    assert parsed.flavor == ArtifactFlavor.PORTABLE_V1
    assert parsed.topology == DiagramTopology.WEIGHTED_CAUSAL_DAG
    assert parsed.viewbox == "0 0 680 468"
    assert parsed.control_labels == ["Driver A", "Driver B"]
    assert "-->" not in parsed.prompt

    report = validate_artifact_html(html_text, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    assert report.passed is True
    assert report.issues == []

    # When widget includes `<input type="range">`, slider normalizer IS injected
    slider_widget = _make_widget(
        widget_html=_make_widget().widget_html.replace(
            "</div>",
            '<input type="range" min="0" max="10" value="5"></div>',
            1,
        )
    )
    html_with_slider = pack_portable_artifact(
        node_id,
        "Prompt with range control",
        SAMPLE_ANSWER,
        slider_widget,
    )
    assert 'id="boom-slider-normalizer"' in html_with_slider
    assert validate_artifact_html(html_with_slider).passed is True


def test_validator_on_all_three_real_psychology_files() -> None:
    expected = {
        "interactive_visual_im_aaf30a58e9e55b7c.html": True,
        "interactive_visual_im_c6a462a14546fbbd.html": True,
        "interactive_visual_im_357e7709832db0ea.html": False,
    }
    for fname, has_citations in expected.items():
        path = PSYCHOLOGY_DIR / fname
        report = validate_artifact_html(path.read_text("utf-8"), artifact_path=str(path))
        assert report.flavor == ArtifactFlavor.LEGACY_LUMINOUS
        assert report.passed is True
        assert all(i.severity != "error" for i in report.issues)
        check_ids = {i.check_id: i.severity for i in report.issues}
        assert check_ids.get("HTML_VALID_CSP_HEAD") == "info"
        if has_citations:
            assert check_ids.get("HDR_CITATIONS_CLEAN") == "warning"
        else:
            assert "HDR_CITATIONS_CLEAN" not in check_ids


def test_validator_every_check_id_and_flavor_severity() -> None:
    valid_html = pack_portable_artifact(
        "abcdef0123456789",
        "Analyze Driver A and Driver B dynamics.",
        SAMPLE_ANSWER,
        _make_widget(),
    )

    # 1. HDR_PARSE
    no_hdr = valid_html.split("<!DOCTYPE html>", 1)[1]
    r_hdr = validate_artifact_html("<!DOCTYPE html>" + no_hdr)
    assert any(i.check_id == "HDR_PARSE" and i.severity == "error" for i in r_hdr.issues)
    assert r_hdr.passed is False

    # 2. HDR_COMMENT_SAFE (raw --> inside Answer causes pre-DOCTYPE dangling text)
    unsafe_comment = valid_html.replace("adaptive drift", "adaptive --> drift")
    r_cs_p = validate_artifact_html(unsafe_comment, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_cs_l = validate_artifact_html(unsafe_comment, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(i.check_id == "HDR_COMMENT_SAFE" and i.severity == "error" for i in r_cs_p.issues)
    assert any(i.check_id == "HDR_COMMENT_SAFE" and i.severity == "warning" for i in r_cs_l.issues)

    # 3. HDR_CITATIONS_CLEAN
    dirty_cit = valid_html.replace("when active.", "when active `, `.")
    r_cit_p = validate_artifact_html(dirty_cit, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_cit_l = validate_artifact_html(dirty_cit, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(
        i.check_id == "HDR_CITATIONS_CLEAN" and i.severity == "error" for i in r_cit_p.issues
    )
    assert any(
        i.check_id == "HDR_CITATIONS_CLEAN" and i.severity == "warning" for i in r_cit_l.issues
    )

    # 4. ANS_FIVE_MOVEMENTS
    short_ans = pack_portable_artifact(
        "abcdef0123456789",
        "Prompt text.",
        "Only a single short paragraph without headings or rules.",
        _make_widget(),
    )
    r_5m_p = validate_artifact_html(short_ans, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_5m_l = validate_artifact_html(short_ans, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(
        i.check_id == "ANS_FIVE_MOVEMENTS" and i.severity == "warning" for i in r_5m_p.issues
    )
    assert any(i.check_id == "ANS_FIVE_MOVEMENTS" and i.severity == "info" for i in r_5m_l.issues)

    # 5. ANS_UI_LABEL_MATCH
    bad_ui_ref = valid_html.replace("**Driver B**.", "**Nonexistent Control**.")
    r_ui_p = validate_artifact_html(bad_ui_ref, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_ui_l = validate_artifact_html(bad_ui_ref, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(
        i.check_id == "ANS_UI_LABEL_MATCH" and i.severity == "warning" for i in r_ui_p.issues
    )
    assert any(i.check_id == "ANS_UI_LABEL_MATCH" and i.severity == "info" for i in r_ui_l.issues)

    # 6. HTML_VALID_CSP_HEAD (CDN host in script-src)
    cdn_csp = valid_html.replace(
        "script-src 'unsafe-inline'",
        "script-src 'unsafe-inline' https://cdn.jsdelivr.net",
    )
    r_csp_p = validate_artifact_html(cdn_csp, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_csp_l = validate_artifact_html(cdn_csp, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(
        i.check_id == "HTML_VALID_CSP_HEAD" and i.severity == "error" for i in r_csp_p.issues
    )
    assert any(i.check_id == "HTML_VALID_CSP_HEAD" and i.severity == "info" for i in r_csp_l.issues)

    # 7. SEC_NO_EXTERNAL_JS (both external script and external stylesheet)
    ext_js = valid_html.replace(
        "</head>",
        '<script src="https://cdn.example.com/lib.js"></script>'
        '<link rel="stylesheet" href="https://cdn.example.com/style.css"></head>',
    )
    r_ext = validate_artifact_html(ext_js)
    assert any(i.check_id == "SEC_NO_EXTERNAL_JS" and i.severity == "error" for i in r_ext.issues)

    # 8. SEC_NO_UNSAFE_DOM
    unsafe_dom = pack_portable_artifact(
        "abcdef0123456789",
        "Prompt.",
        SAMPLE_ANSWER,
        _make_widget(
            widget_js=(
                "document.body.innerHTML = 'bad';\n"
                "window.pageVault.save('viz.state', {});"
            )
        ),
    )
    r_dom_p = validate_artifact_html(unsafe_dom, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_dom_l = validate_artifact_html(unsafe_dom, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(i.check_id == "SEC_NO_UNSAFE_DOM" and i.severity == "error" for i in r_dom_p.issues)
    assert any(
        i.check_id == "SEC_NO_UNSAFE_DOM" and i.severity == "warning" for i in r_dom_l.issues
    )

    # 9. SVG_PRESENT_AND_VIEWBOX
    no_svg = valid_html.replace("<svg ", "<div ").replace("</svg>", "</div>")
    r_svg = validate_artifact_html(no_svg)
    assert any(
        i.check_id == "SVG_PRESENT_AND_VIEWBOX" and i.severity == "error" for i in r_svg.issues
    )

    # 10. SVG_TOKEN_COLORS
    hex_svg = valid_html.replace('fill="var(--surface-container)"', 'fill="#ff00aa"')
    r_hex_p = validate_artifact_html(hex_svg, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_hex_l = validate_artifact_html(hex_svg, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(i.check_id == "SVG_TOKEN_COLORS" and i.severity == "error" for i in r_hex_p.issues)
    assert any(i.check_id == "SVG_TOKEN_COLORS" and i.severity == "info" for i in r_hex_l.issues)

    # 11. UI_WIDGET_CONTAINER
    no_live = valid_html.replace('aria-live="polite"', "")
    r_live = validate_artifact_html(no_live)
    assert any(i.check_id == "UI_WIDGET_CONTAINER" and i.severity == "error" for i in r_live.issues)

    # 12. STATE_PAGE_VAULT
    no_vault = pack_portable_artifact(
        "abcdef0123456789",
        "Prompt.",
        SAMPLE_ANSWER,
        _make_widget(widget_js="const state = { a: 1 };"),
    )
    r_vp = validate_artifact_html(no_vault, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_vl = validate_artifact_html(no_vault, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(i.check_id == "STATE_PAGE_VAULT" and i.severity == "error" for i in r_vp.issues)
    assert any(i.check_id == "STATE_PAGE_VAULT" and i.severity == "info" for i in r_vl.issues)

    # 13. A11Y_REDUCED_MOTION
    no_rm = pack_portable_artifact(
        "abcdef0123456789",
        "Prompt.",
        SAMPLE_ANSWER,
        _make_widget(widget_css="@keyframes pulse { from { opacity: 0.5; } to { opacity: 1; } }"),
    )
    r_rm_p = validate_artifact_html(no_rm, expected_flavor=ArtifactFlavor.PORTABLE_V1)
    r_rm_l = validate_artifact_html(no_rm, expected_flavor=ArtifactFlavor.LEGACY_LUMINOUS)
    assert any(
        i.check_id == "A11Y_REDUCED_MOTION" and i.severity == "warning" for i in r_rm_p.issues
    )
    assert any(i.check_id == "A11Y_REDUCED_MOTION" and i.severity == "info" for i in r_rm_l.issues)
