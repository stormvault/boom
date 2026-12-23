"""Static validator enforcing all §2.4.F invariants for portable_v1 and legacy_luminous HTML."""

from __future__ import annotations

import re
from typing import Literal

from boom_drill.corpus.parser import (
    HEADER_RE,
    DomSummary,
    analyze_answer_anatomy,
    detect_flavor,
    extract_dom_summary,
    has_citation_artifacts,
)
from boom_drill.models.domain import ArtifactFlavor, ValidationIssue, ValidationReport

Severity = Literal["error", "warning", "info"]

_DOCTYPE_RE = re.compile(r"<!DOCTYPE\s+html\b", re.IGNORECASE)
_COMMENT_CLOSE_RE = re.compile(r"--!?>")
_VIEWBOX_INT_RE = re.compile(r"^0\s+0\s+\d+\s+\d+$")
_UNSAFE_DOM_RE = re.compile(
    r"\.(?:innerHTML|outerHTML)\b"
    r"|\binsertAdjacentHTML\b"
    r"|\bdocument\.write\s*\("
    r"|\beval\s*\("
    r"|\bnew\s+Function\b"
)
_PAGE_VAULT_RE = re.compile(r"\bpageVault\b")
_VIZ_STATE_KEY_RE = re.compile(r"""['"]viz\.state['"]""")
_KEYFRAMES_RE = re.compile(r"@keyframes\b", re.IGNORECASE)
_REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion", re.IGNORECASE)
_BOLD_RE = re.compile(r"\*\*([^\n*]+?)\*\*")
_STRIP_SCRIPT_STYLE_RE = re.compile(
    r"<(?:script|style)\b[^>]*>.*?</(?:script|style)>",
    re.DOTALL | re.IGNORECASE,
)
_SVG_BLOCK_RE = re.compile(r"<svg\b[^>]*>.*?</svg>", re.DOTALL | re.IGNORECASE)
_SVG_HEX_COLOR_RE = re.compile(
    r"""(?:\b(?:fill|stroke|stop-color|flood-color|lighting-color|color|background(?:-color)?)\s*(?:=\s*["']|:)\s*)#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b""",
    re.IGNORECASE,
)
_EXTERNAL_URL_RE = re.compile(r"^(?:https?:)?//", re.IGNORECASE)
_CDN_HOST_RE = re.compile(
    r"(?:https?://|gstatic|jsdelivr|cdnjs|unpkg|d3js\.org|cdn\.plot\.ly|"
    r"tailwindcss|esm\.sh|ajax\.googleapis\.com)",
    re.IGNORECASE,
)

_RUNTIME_SCRIPT_IDS = frozenset(
    {
        "boom-theme-init",
        "boom-page-vault",
        "boom-a11y-helper",
        "boom-slider-normalizer",
        "artifact-state-bridge",
        "lumi-chart-guard",
        "lumi-os-theme-init",
        "lumi-a11y-normalizer",
    }
)
_RUNTIME_STYLE_IDS = frozenset(
    {
        "boom-lumi-tokens",
        "lumi-runtime",
        "lumi-surface-button-fallbacks",
    }
)

_SEVERITY_MATRIX: dict[str, tuple[Severity, Severity]] = {
    # check_id: (portable_v1 severity, legacy_luminous severity)
    "HDR_PARSE": ("error", "error"),
    "HDR_COMMENT_SAFE": ("error", "warning"),
    "HDR_CITATIONS_CLEAN": ("error", "warning"),
    "ANS_FIVE_MOVEMENTS": ("warning", "info"),
    "ANS_UI_LABEL_MATCH": ("warning", "info"),
    "HTML_VALID_CSP_HEAD": ("error", "info"),
    "SEC_NO_EXTERNAL_JS": ("error", "error"),
    "SEC_NO_UNSAFE_DOM": ("error", "warning"),
    "SVG_PRESENT_AND_VIEWBOX": ("error", "error"),
    "SVG_TOKEN_COLORS": ("error", "info"),
    "UI_WIDGET_CONTAINER": ("error", "error"),
    "STATE_PAGE_VAULT": ("error", "info"),
    "A11Y_REDUCED_MOTION": ("warning", "info"),
}


def _severity(check_id: str, flavor: ArtifactFlavor) -> Severity:
    portable_sev, legacy_sev = _SEVERITY_MATRIX[check_id]
    return portable_sev if flavor == ArtifactFlavor.PORTABLE_V1 else legacy_sev


def _add_issue(
    issues: list[ValidationIssue],
    check_id: str,
    flavor: ArtifactFlavor,
    message: str,
) -> None:
    issues.append(
        ValidationIssue(
            check_id=check_id,
            severity=_severity(check_id, flavor),
            message=message,
        )
    )


def _normalize_label(label: str) -> str:
    return " ".join(label.lower().split())


def _label_matches_controls(bold_label: str, normalized_controls: list[str]) -> bool:
    needle = _normalize_label(bold_label)
    if not needle:
        return True
    return any(needle == ctrl or needle in ctrl or ctrl in needle for ctrl in normalized_controls)


def _bespoke_scripts(dom: DomSummary) -> list[str]:
    results: list[str] = []
    for script in dom.scripts:
        script_id = script.attrs.get("id", "")
        if script_id in _RUNTIME_SCRIPT_IDS:
            continue
        if "luminous-slider-normalizer" in script.body:
            continue
        if script.body.strip():
            results.append(script.body)
    return results


def _bespoke_styles(dom: DomSummary) -> list[str]:
    results: list[str] = []
    for style in dom.styles:
        style_id = style.attrs.get("id", "")
        if style_id in _RUNTIME_STYLE_IDS:
            continue
        if style.body.strip():
            results.append(style.body)
    return results


def _extract_csp_directive(csp_content: str, directive_name: str) -> str | None:
    for part in csp_content.split(";"):
        stripped = part.strip()
        if not stripped:
            continue
        tokens = stripped.split(None, 1)
        if tokens[0].lower() == directive_name.lower():
            return tokens[1] if len(tokens) > 1 else ""
    return None


def validate_artifact_html(
    raw_html: str,
    *,
    expected_flavor: ArtifactFlavor | None = None,
    artifact_path: str | None = None,
) -> ValidationReport:
    """Validate an interactive Prompt/Answer HTML artifact against all §2.4.F invariants."""
    header_match = HEADER_RE.match(raw_html)
    doctype_match = _DOCTYPE_RE.search(raw_html)

    html_for_dom = raw_html[header_match.end() :] if header_match else raw_html
    dom = extract_dom_summary(html_for_dom)
    flavor = (
        expected_flavor
        if expected_flavor is not None
        else detect_flavor(html_for_dom, dom=dom)
    )
    issues: list[ValidationIssue] = []

    # 1. HDR_PARSE & 2. HDR_COMMENT_SAFE
    prompt_text = ""
    answer_text = ""
    if header_match is None:
        _add_issue(
            issues,
            "HDR_PARSE",
            flavor,
            "Missing or malformed leading <!-- Prompt: ... --> and <!-- Answer: ... --> comments",
        )
        preamble = raw_html[: doctype_match.start()] if doctype_match else raw_html[:4096]
        close_count = len(_COMMENT_CLOSE_RE.findall(preamble))
        if close_count > 2 or "--!>" in preamble:
            _add_issue(
                issues,
                "HDR_COMMENT_SAFE",
                flavor,
                "Raw `-->` or `--!>` sequence prematurely terminated a header comment",
            )
    else:
        prompt_text = header_match.group(1).strip()
        answer_text = header_match.group(2).strip()
        after_header = raw_html[header_match.end() :]
        after_doctype = _DOCTYPE_RE.search(after_header)

        if not prompt_text or not answer_text:
            _add_issue(
                issues,
                "HDR_PARSE",
                flavor,
                "Prompt and Answer header comments must both be non-empty",
            )
        elif after_doctype is None:
            _add_issue(
                issues,
                "HDR_PARSE",
                flavor,
                "Missing `<!DOCTYPE html>` following leading Prompt/Answer comments",
            )

        gap_before_doctype = (
            after_header[: after_doctype.start()].strip() if after_doctype is not None else ""
        )
        if (
            _COMMENT_CLOSE_RE.search(prompt_text)
            or _COMMENT_CLOSE_RE.search(answer_text)
            or gap_before_doctype
        ):
            _add_issue(
                issues,
                "HDR_COMMENT_SAFE",
                flavor,
                "Header comment contains unsafe `-->`/`--!>` sequence or trailing pre-DOCTYPE text",
            )

    # 3. HDR_CITATIONS_CLEAN & 4. ANS_FIVE_MOVEMENTS & 5. ANS_UI_LABEL_MATCH
    if answer_text:
        citation_hits = has_citation_artifacts(answer_text)
        if citation_hits:
            sample = ", ".join(repr(x) for x in citation_hits[:4])
            _add_issue(
                issues,
                "HDR_CITATIONS_CLEAN",
                flavor,
                f"Malformed citation artifacts detected in Answer ({len(citation_hits)}): {sample}",
            )

        anatomy = analyze_answer_anatomy(answer_text)
        missing_parts: list[str] = []
        if not anatomy.opening_vignette:
            missing_parts.append("opening vignette")
        if len(anatomy.mechanism_headings) < 2:
            count = len(anatomy.mechanism_headings)
            missing_parts.append(f">=2 mechanism headings (found {count})")
        if not anatomy.diagram_intro_bridge:
            missing_parts.append("`---` diagram intro delimiter")
        if missing_parts:
            _add_issue(
                issues,
                "ANS_FIVE_MOVEMENTS",
                flavor,
                "Answer missing 5-movement elements: " + ", ".join(missing_parts),
            )

        m5_bold = [
            " ".join(m.group(1).split())
            for m in _BOLD_RE.finditer(anatomy.guided_interaction_callout)
            if m.group(1).strip()
        ]
        target_bold = m5_bold if m5_bold else anatomy.bold_ui_labels
        if target_bold:
            norm_controls = [_normalize_label(lbl) for lbl in dom.control_labels]
            unmatched = [
                lbl for lbl in target_bold if not _label_matches_controls(lbl, norm_controls)
            ]
            if unmatched:
                _add_issue(
                    issues,
                    "ANS_UI_LABEL_MATCH",
                    flavor,
                    "Bold UI label(s) in Answer not found in widget controls: "
                    + ", ".join(unmatched),
                )

    # 6. HTML_VALID_CSP_HEAD
    csp_metas = [
        m
        for m in dom.metas
        if m.attrs.get("http-equiv", "").strip().lower() == "content-security-policy"
    ]
    if not csp_metas:
        _add_issue(
            issues,
            "HTML_VALID_CSP_HEAD",
            flavor,
            "Missing `<meta http-equiv=\"Content-Security-Policy\">` tag",
        )
    else:
        csp_problems: list[str] = []
        if any(not m.in_head for m in csp_metas):
            csp_problems.append("CSP meta tag appears outside `<head>`")
        head_csps = [m.attrs.get("content", "") for m in csp_metas if m.in_head]
        csp_content = head_csps[0] if head_csps else csp_metas[0].attrs.get("content", "")
        default_src = _extract_csp_directive(csp_content, "default-src")
        if default_src is None or "'none'" not in default_src:
            csp_problems.append("CSP missing `default-src 'none'`")
        script_src = _extract_csp_directive(csp_content, "script-src") or ""
        if _CDN_HOST_RE.search(script_src):
            csp_problems.append("CSP `script-src` allows external CDN host(s)")
        if csp_problems:
            _add_issue(
                issues,
                "HTML_VALID_CSP_HEAD",
                flavor,
                "; ".join(csp_problems),
            )

    # 7. SEC_NO_EXTERNAL_JS
    external_scripts = [
        s.attrs.get("src", "") for s in dom.scripts if s.attrs.get("src", "").strip()
    ]
    external_stylesheets = [
        lnk.attrs.get("href", "")
        for lnk in dom.links
        if "stylesheet" in lnk.attrs.get("rel", "").lower().split()
        and _EXTERNAL_URL_RE.match(lnk.attrs.get("href", "").strip())
    ]
    if external_scripts or external_stylesheets:
        _add_issue(
            issues,
            "SEC_NO_EXTERNAL_JS",
            flavor,
            f"External runtime assets disallowed (scripts={external_scripts!r}, "
            f"stylesheets={external_stylesheets!r})",
        )

    # 8. SEC_NO_UNSAFE_DOM
    bespoke_js_list = _bespoke_scripts(dom)
    combined_bespoke_js = "\n".join(bespoke_js_list)
    unsafe_matches = sorted({m.group(0) for m in _UNSAFE_DOM_RE.finditer(combined_bespoke_js)})
    if unsafe_matches:
        _add_issue(
            issues,
            "SEC_NO_UNSAFE_DOM",
            flavor,
            "Unsafe DOM/eval primitive(s) in bespoke script: " + ", ".join(unsafe_matches),
        )

    # 9. SVG_PRESENT_AND_VIEWBOX
    valid_viewboxes = [
        vb for vb in dom.svg_viewboxes if vb is not None and _VIEWBOX_INT_RE.fullmatch(vb.strip())
    ]
    if not dom.svg_viewboxes:
        _add_issue(
            issues,
            "SVG_PRESENT_AND_VIEWBOX",
            flavor,
            "Artifact contains no inline `<svg>` element",
        )
    elif not valid_viewboxes:
        _add_issue(
            issues,
            "SVG_PRESENT_AND_VIEWBOX",
            flavor,
            f"Inline `<svg>` lacks integer `viewBox=\"0 0 W H\"` (found {dom.svg_viewboxes!r})",
        )

    # 10. SVG_TOKEN_COLORS
    dom_without_code = _STRIP_SCRIPT_STYLE_RE.sub("", html_for_dom)
    svg_hex_hits: list[str] = []
    for svg_match in _SVG_BLOCK_RE.finditer(dom_without_code):
        for hex_match in _SVG_HEX_COLOR_RE.finditer(svg_match.group(0)):
            svg_hex_hits.append(hex_match.group(0).strip())
    if svg_hex_hits:
        sample = ", ".join(svg_hex_hits[:5])
        _add_issue(
            issues,
            "SVG_TOKEN_COLORS",
            flavor,
            f"Hardcoded hex color(s) inside `<svg>` (must use CSS tokens): {sample}",
        )

    # 11. UI_WIDGET_CONTAINER
    ui_missing: list[str] = []
    if not dom.has_widget_container:
        ui_missing.append("`.widget-container`")
    if dom.interactive_control_count < 2:
        ui_missing.append(f">=2 interactive controls (found {dom.interactive_control_count})")
    if not dom.has_aria_live_polite:
        ui_missing.append('`aria-live="polite"` region')
    if ui_missing:
        _add_issue(
            issues,
            "UI_WIDGET_CONTAINER",
            flavor,
            "Widget missing required UI/accessibility elements: " + ", ".join(ui_missing),
        )

    # 12. STATE_PAGE_VAULT
    has_vault_ref = bool(_PAGE_VAULT_RE.search(combined_bespoke_js))
    has_state_key = bool(_VIZ_STATE_KEY_RE.search(combined_bespoke_js))
    if not (has_vault_ref and has_state_key):
        _add_issue(
            issues,
            "STATE_PAGE_VAULT",
            flavor,
            "Bespoke script must persist state via `window.pageVault` using key `'viz.state'`",
        )

    # 13. A11Y_REDUCED_MOTION
    combined_bespoke_css = "\n".join(_bespoke_styles(dom))
    if _KEYFRAMES_RE.search(combined_bespoke_css) and not _REDUCED_MOTION_RE.search(
        combined_bespoke_css
    ):
        _add_issue(
            issues,
            "A11Y_REDUCED_MOTION",
            flavor,
            "Bespoke `<style>` defines `@keyframes` without a `prefers-reduced-motion` media query",
        )

    passed = not any(issue.severity == "error" for issue in issues)
    return ValidationReport(
        artifact_path=artifact_path,
        flavor=flavor,
        passed=passed,
        issues=issues,
    )


__all__ = ["validate_artifact_html"]
