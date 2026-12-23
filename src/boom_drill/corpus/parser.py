"""Corpus parser, HTML5 comment sanitizer, citation cleaner, and DOM extractor."""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from boom_drill.models.domain import (
    AnswerAnatomy,
    ArtifactFlavor,
    DiagramTopology,
    ParsedArtifact,
)

HEADER_RE = re.compile(
    r"^\ufeff?\s*<!--\s*Prompt:\s*\r?\n?(.*?)\s*-->\s*<!--\s*Answer:\s*\r?\n?(.*?)\s*-->",
    re.DOTALL,
)

FILENAME_RE = re.compile(r"^interactive_visual_im_([0-9a-f]{16})\.html$")
NODE_ID_RE = re.compile(r"^[0-9a-f]{16}$")

_HR_SPLIT_RE = re.compile(r"(?m)^[ \t]*---[ \t]*$")
_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*#*\s*$")
_ANY_HEADING_RE = re.compile(r"^#{1,6}\s+")
_BOLD_SPAN_RE = re.compile(r"\*\*([^\n*]+?)\*\*")
_FENCE_RE = re.compile(r"^[ \t]*```")
_COMMENT_CLOSE_RE = re.compile(r"--!?>")

# Citation remnant patterns observed in Gemini web exports (preserving valid `code` spans).
_CITATION_COMMA_TICKS_RE = re.compile(r"[ \t]*(?:`,\s*)+`+(?=[.,;:!?—–)\]]|\s|$)")
_CITATION_EMPTY_DOUBLE_TICK_RE = re.compile(r"[ \t]+(?<!`)``(?!`)(?=[.,;:!?—–)\]]|\s|$)")
_CITATION_DANGLING_TICK_RE = re.compile(r"[ \t]+(?<!`)`(?!`)(?=[.,;:!?—–)\]])")
_CITATION_COMMA_PERIOD_RE = re.compile(r"(?<!\.),\.(?!\.)")

_VALID_TOPOLOGIES = {t.value: t for t in DiagramTopology}


@dataclass
class MetaTagInfo:
    attrs: dict[str, str]
    in_head: bool


@dataclass
class ScriptTagInfo:
    attrs: dict[str, str]
    body: str


@dataclass
class StyleTagInfo:
    attrs: dict[str, str]
    body: str


@dataclass
class LinkTagInfo:
    attrs: dict[str, str]


@dataclass
class DomSummary:
    title: str = ""
    html_attrs: dict[str, str] = field(default_factory=dict)
    metas: list[MetaTagInfo] = field(default_factory=list)
    scripts: list[ScriptTagInfo] = field(default_factory=list)
    styles: list[StyleTagInfo] = field(default_factory=list)
    links: list[LinkTagInfo] = field(default_factory=list)
    svg_viewboxes: list[str | None] = field(default_factory=list)
    control_labels: list[str] = field(default_factory=list)
    interactive_control_count: int = 0
    has_widget_container: bool = False
    has_aria_live_polite: bool = False
    has_range_input: bool = False
    has_tablist: bool = False
    has_radiogroup: bool = False
    has_segmented_group: bool = False
    widget_topology_attr: str | None = None


class _ArtifactHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.summary = DomSummary()
        self._in_head = False
        self._in_body = False
        self._in_title = False
        self._title_parts: list[str] = []
        self._in_script = False
        self._script_attrs: dict[str, str] = {}
        self._script_parts: list[str] = []
        self._in_style = False
        self._style_attrs: dict[str, str] = {}
        self._style_parts: list[str] = []
        self._in_button = False
        self._button_parts: list[str] = []
        self._button_aria_label: str = ""
        self._seen_labels: set[str] = set()

    def _add_label(self, label: str) -> None:
        cleaned = " ".join(label.split())
        if cleaned and cleaned not in self._seen_labels:
            self._seen_labels.add(cleaned)
            self.summary.control_labels.append(cleaned)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag_lower == "html":
            self.summary.html_attrs = attr_map
            if "data-boom-topology" in attr_map:
                self.summary.widget_topology_attr = attr_map["data-boom-topology"]
            return
        if tag_lower == "head":
            self._in_head = True
            return
        if tag_lower == "body":
            self._in_head = False
            self._in_body = True
            return

        if tag_lower == "script":
            self._in_script = True
            self._script_attrs = attr_map
            self._script_parts = []
            return
        if tag_lower == "style":
            self._in_style = True
            self._style_attrs = attr_map
            self._style_parts = []
            return

        if self._in_script or self._in_style:
            return

        if tag_lower == "title":
            self._in_title = True
            self._title_parts = []
            return
        if tag_lower == "meta":
            self.summary.metas.append(MetaTagInfo(attrs=attr_map, in_head=self._in_head))
            return
        if tag_lower == "link":
            self.summary.links.append(LinkTagInfo(attrs=attr_map))
            return

        if not self._in_body:
            return

        classes = set(attr_map.get("class", "").split())
        role = attr_map.get("role", "").lower()

        if "widget-container" in classes:
            self.summary.has_widget_container = True
            if "data-boom-topology" in attr_map and not self.summary.widget_topology_attr:
                self.summary.widget_topology_attr = attr_map["data-boom-topology"]
        if "lumi-segmented-group" in classes:
            self.summary.has_segmented_group = True
        if role == "tablist":
            self.summary.has_tablist = True
        if role == "radiogroup":
            self.summary.has_radiogroup = True
        if attr_map.get("aria-live", "").lower() == "polite":
            self.summary.has_aria_live_polite = True
        if tag_lower == "input" and attr_map.get("type", "").lower() == "range":
            self.summary.has_range_input = True
        if tag_lower == "svg":
            self.summary.svg_viewboxes.append(attr_map.get("viewbox") or None)

        if tag_lower == "button":
            self.summary.interactive_control_count += 1
            self._in_button = True
            self._button_parts = []
            self._button_aria_label = attr_map.get("aria-label", "")
        elif role in {"button", "tab", "radio"}:
            self.summary.interactive_control_count += 1
            aria_label = attr_map.get("aria-label", "")
            if aria_label and tag_lower not in {"g", "svg", "path", "rect", "circle"}:
                self._add_label(aria_label)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        tag_lower = tag.lower()
        if tag_lower in {"script", "style", "title", "button"}:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower == "head":
            self._in_head = False
        elif tag_lower == "body":
            self._in_body = False
        elif tag_lower == "title" and self._in_title:
            self._in_title = False
            self.summary.title = " ".join("".join(self._title_parts).split())
        elif tag_lower == "script" and self._in_script:
            self._in_script = False
            self.summary.scripts.append(
                ScriptTagInfo(attrs=self._script_attrs, body="".join(self._script_parts))
            )
            self._script_parts = []
        elif tag_lower == "style" and self._in_style:
            self._in_style = False
            self.summary.styles.append(
                StyleTagInfo(attrs=self._style_attrs, body="".join(self._style_parts))
            )
            self._style_parts = []
        elif tag_lower == "button" and self._in_button:
            self._in_button = False
            text = " ".join("".join(self._button_parts).split())
            if text:
                self._add_label(text)
            elif self._button_aria_label:
                self._add_label(self._button_aria_label)
            self._button_parts = []
            self._button_aria_label = ""

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._script_parts.append(data)
        elif self._in_style:
            self._style_parts.append(data)
        elif self._in_title:
            self._title_parts.append(data)
        elif self._in_button and self._in_body:
            self._button_parts.append(data)


def extract_dom_summary(html_text: str) -> DomSummary:
    """Parse HTML safely (ignoring comments inside CSS/JS) and summarize structural metadata."""
    parser = _ArtifactHTMLParser()
    parser.feed(html_text)
    parser.close()
    return parser.summary


def generate_node_id(deterministic_seed: str | None = None) -> str:
    """Generate a 16-char lowercase hex artifact/node identifier."""
    if deterministic_seed is None:
        return secrets.token_hex(8)
    return hashlib.sha256(deterministic_seed.encode("utf-8")).hexdigest()[:16]


def artifact_filename(node_id: str) -> str:
    """Return canonical `interactive_visual_im_<16hex>.html` filename for `node_id`."""
    if not NODE_ID_RE.fullmatch(node_id):
        raise ValueError(f"Invalid 16-hex node_id: {node_id!r}")
    return f"interactive_visual_im_{node_id}.html"


def sanitize_comment_body(text: str) -> str:
    """Make text strictly HTML5 comment-safe while preserving Markdown `---` rules."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    # Neutralize `--!>` before `-->` so no partial sequences remain.
    sanitized = normalized.replace("--!>", "\u2014!>").replace("-->", "\u2192")
    # Guard against chained edge cases (e.g., `--->`, `--!>`).
    while _COMMENT_CLOSE_RE.search(sanitized):
        sanitized = sanitized.replace("--!>", "\u2014!>").replace("-->", "\u2192")

    sanitized = sanitized.strip()
    while sanitized.startswith(("->", ">")):
        if sanitized.startswith("->"):
            sanitized = sanitized[2:].lstrip()
        elif sanitized.startswith(">"):
            sanitized = sanitized[1:].lstrip()

    while sanitized.endswith("<!-"):
        sanitized = sanitized[:-3].rstrip()

    assert not _COMMENT_CLOSE_RE.search(sanitized), "Sanitized comment still contains --!?>"
    return sanitized


def _strip_fenced_blocks_and_transform(text: str) -> str:
    """Apply citation cleanup only outside fenced code blocks."""
    out_lines: list[str] = []
    in_fence = False
    for line in text.splitlines(keepends=True):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if in_fence:
            out_lines.append(line)
            continue
        cleaned = _CITATION_COMMA_TICKS_RE.sub("", line)
        cleaned = _CITATION_EMPTY_DOUBLE_TICK_RE.sub("", cleaned)
        cleaned = _CITATION_DANGLING_TICK_RE.sub("", cleaned)
        cleaned = _CITATION_COMMA_PERIOD_RE.sub(".", cleaned)
        out_lines.append(cleaned)
    return "".join(out_lines)


def clean_citation_artifacts(text: str) -> str:
    """Strip broken Gemini web-export citation remnants while preserving valid inline code."""
    return _strip_fenced_blocks_and_transform(text)


def has_citation_artifacts(text: str) -> list[str]:
    """Return list of malformed citation remnants found outside fenced code blocks."""
    findings: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for pattern in (
            _CITATION_COMMA_TICKS_RE,
            _CITATION_EMPTY_DOUBLE_TICK_RE,
            _CITATION_DANGLING_TICK_RE,
            _CITATION_COMMA_PERIOD_RE,
        ):
            for match in pattern.finditer(line):
                token = match.group(0).strip()
                if token:
                    findings.append(token)
    return findings


def _extract_bold_spans(text: str) -> list[str]:
    seen: set[str] = set()
    labels: list[str] = []
    for match in _BOLD_SPAN_RE.finditer(text):
        cleaned = " ".join(match.group(1).split())
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            labels.append(cleaned)
    return labels


def analyze_answer_anatomy(answer_md: str) -> AnswerAnatomy:
    """Decompose an Answer Markdown body into its 5-movement rhetorical structure."""
    normalized = answer_md.replace("\r\n", "\n").replace("\r", "\n").strip()
    parts = _HR_SPLIT_RE.split(normalized)

    if len(parts) >= 3:
        prose_before_diagram = "\n\n---\n\n".join(p.strip() for p in parts[:-2]).strip()
        diagram_intro_bridge = parts[-2].strip()
        guided_interaction_callout = parts[-1].strip()
    elif len(parts) == 2:
        prose_before_diagram = parts[0].strip()
        tail_paragraphs = [
            para.strip() for para in re.split(r"\n\s*\n", parts[1].strip()) if para.strip()
        ]
        if len(tail_paragraphs) >= 2:
            diagram_intro_bridge = tail_paragraphs[0]
            guided_interaction_callout = "\n\n".join(tail_paragraphs[1:])
        elif len(tail_paragraphs) == 1:
            diagram_intro_bridge = tail_paragraphs[0]
            guided_interaction_callout = ""
        else:
            diagram_intro_bridge = ""
            guided_interaction_callout = ""
    else:
        prose_before_diagram = normalized
        diagram_intro_bridge = ""
        guided_interaction_callout = ""

    vignette_lines: list[str] = []
    mechanism_headings: list[str] = []
    in_fence = False
    seen_first_heading = False

    for line in prose_before_diagram.splitlines():
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            if not seen_first_heading:
                vignette_lines.append(line)
            continue
        if not in_fence and _ANY_HEADING_RE.match(line):
            seen_first_heading = True
            h_match = _HEADING_RE.match(line)
            if h_match:
                mechanism_headings.append(h_match.group(2).strip())
            continue
        if not seen_first_heading:
            vignette_lines.append(line)

    opening_vignette = "\n".join(vignette_lines).strip()
    if not opening_vignette and prose_before_diagram:
        first_para = next(
            (p.strip() for p in re.split(r"\n\s*\n", prose_before_diagram) if p.strip()),
            "",
        )
        opening_vignette = first_para

    callout_and_bridge = "\n".join(
        chunk for chunk in (diagram_intro_bridge, guided_interaction_callout) if chunk
    )
    bold_ui_labels = _extract_bold_spans(callout_and_bridge)
    word_count = len(normalized.split())

    return AnswerAnatomy(
        opening_vignette=opening_vignette,
        mechanism_headings=mechanism_headings,
        prose_before_diagram=prose_before_diagram,
        diagram_intro_bridge=diagram_intro_bridge,
        guided_interaction_callout=guided_interaction_callout,
        bold_ui_labels=bold_ui_labels,
        word_count=word_count,
    )


def detect_flavor(html_body: str, dom: DomSummary | None = None) -> ArtifactFlavor:
    """Detect whether an HTML artifact uses `portable_v1` or `legacy_luminous`."""
    summary = dom if dom is not None else extract_dom_summary(html_body)
    explicit = summary.html_attrs.get("data-boom-flavor", "").strip().lower()
    if explicit == ArtifactFlavor.PORTABLE_V1.value:
        return ArtifactFlavor.PORTABLE_V1
    if explicit == ArtifactFlavor.LEGACY_LUMINOUS.value:
        return ArtifactFlavor.LEGACY_LUMINOUS

    script_ids = {s.attrs.get("id", "") for s in summary.scripts}
    style_ids = {s.attrs.get("id", "") for s in summary.styles}
    has_legacy_meta = any("data-bard-widget-csp" in m.attrs for m in summary.metas)

    if (
        has_legacy_meta
        or "lumi-runtime" in style_ids
        or "artifact-state-bridge" in script_ids
        or "lumi-a11y-normalizer" in script_ids
    ):
        return ArtifactFlavor.LEGACY_LUMINOUS
    if "boom-lumi-tokens" in style_ids or "boom-page-vault" in script_ids:
        return ArtifactFlavor.PORTABLE_V1

    has_head_csp = any(
        m.in_head and m.attrs.get("http-equiv", "").lower() == "content-security-policy"
        for m in summary.metas
    )
    return ArtifactFlavor.PORTABLE_V1 if has_head_csp else ArtifactFlavor.LEGACY_LUMINOUS


def infer_topology(dom: DomSummary, html_body: str) -> DiagramTopology:
    """Determine the canonical diagram topology from explicit attributes or DOM structure."""
    if dom.widget_topology_attr and dom.widget_topology_attr in _VALID_TOPOLOGIES:
        return _VALID_TOPOLOGIES[dom.widget_topology_attr]

    title_lower = dom.title.lower()
    if dom.has_tablist or dom.has_segmented_group or "bifurcation" in title_lower:
        return DiagramTopology.DUAL_BRANCH_BIFURCATION
    if dom.has_radiogroup or "triad" in title_lower or "meter-fill" in html_body:
        return DiagramTopology.SYSTEMIC_INTERACTION_TRIAD
    if any(k in title_lower for k in ("feedback loop", "state machine", "oscillat", "cycle")):
        return DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE
    return DiagramTopology.WEIGHTED_CAUSAL_DAG


def parse_artifact_text(
    raw: str,
    filename: str,
    source_path: Path | None = None,
) -> ParsedArtifact:
    """Parse a Prompt/Answer interactive HTML artifact string into `ParsedArtifact`."""
    match = HEADER_RE.match(raw)
    if match is None:
        raise ValueError(
            f"Artifact {filename!r} is missing valid leading <!-- Prompt: --> / <!-- Answer: --> "
            "header comments"
        )

    prompt = match.group(1).strip()
    answer_markdown = match.group(2).strip()
    html_body_after_comments = raw[match.end() :].lstrip("\r\n")

    dom = extract_dom_summary(html_body_after_comments)
    flavor = detect_flavor(html_body_after_comments, dom=dom)
    topology = infer_topology(dom, html_body_after_comments)

    base_name = Path(filename).name
    fn_match = FILENAME_RE.match(base_name)
    if fn_match:
        node_id = fn_match.group(1)
    else:
        attr_node_id = dom.html_attrs.get("data-boom-node-id", "")
        node_id = attr_node_id if NODE_ID_RE.fullmatch(attr_node_id) else generate_node_id(raw)

    raw_bytes = raw.encode("utf-8")
    viewbox = next((vb for vb in dom.svg_viewboxes if vb), None)

    return ParsedArtifact(
        node_id=node_id,
        filename=base_name,
        source_path=str(source_path) if source_path is not None else None,
        flavor=flavor,
        prompt=prompt,
        answer_markdown=answer_markdown,
        answer_anatomy=analyze_answer_anatomy(answer_markdown),
        title=dom.title or "Interactive Visual Diagram",
        topology=topology,
        viewbox=viewbox,
        control_labels=dom.control_labels,
        html_body_after_comments=html_body_after_comments,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        byte_size=len(raw_bytes),
    )


def parse_artifact_file(path: Path) -> ParsedArtifact:
    """Read and parse a Prompt/Answer HTML artifact from disk."""
    resolved = Path(path)
    raw = resolved.read_text(encoding="utf-8")
    return parse_artifact_text(raw, filename=resolved.name, source_path=resolved)


__all__ = [
    "DomSummary",
    "FILENAME_RE",
    "HEADER_RE",
    "NODE_ID_RE",
    "analyze_answer_anatomy",
    "artifact_filename",
    "clean_citation_artifacts",
    "detect_flavor",
    "extract_dom_summary",
    "generate_node_id",
    "has_citation_artifacts",
    "infer_topology",
    "parse_artifact_file",
    "parse_artifact_text",
    "sanitize_comment_body",
]
