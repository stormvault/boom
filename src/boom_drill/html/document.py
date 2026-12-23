"""Standalone visual HTML5 document compiler and static public portal renderer."""

from __future__ import annotations

import html
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from markdown_it import MarkdownIt
from pydantic import BaseModel, ConfigDict, Field

from boom_drill.corpus.parser import HEADER_RE, clean_citation_artifacts
from boom_drill.models.domain import (
    AnswerAnatomy,
    ArtifactFlavor,
    DiagramTopology,
    ExplorationEdge,
    ExplorationNode,
    ExplorationSession,
    FollowUpOperator,
    FollowUpSuggestion,
    ParsedArtifact,
)

ROOT_PSYCHOLOGY_ID = "aaf30a58e9e55b7c"
FATHER_TRIAD_ID = "c6a462a14546fbbd"
BIFURCATION_ID = "357e7709832db0ea"

_MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table")

_HR_LINE_RE = re.compile(r"^[ \t]*-{3,}[ \t]*$")
_FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")
_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_LEADING_NUM_RE = re.compile(r"^\d+[.)]\s+")
_TITLE_SUFFIX_RE = re.compile(
    r"\s+(?:interactive\s+)?(?:visual\s+)?"
    r"(?:diagram|visualizer|simulator|explorer|widget|chart|interactive)\s*$",
    re.IGNORECASE,
)
_PROMPT_LEADIN_RE = re.compile(
    r"^(?:"
    r"extrapolate\s+on\s+(?:the\s+)?(?:potential\s+and/or\s+known\s+)?|"
    r"what\s+are\s+the\s+|"
    r"what\s+is\s+the\s+|"
    r"explain\s+(?:the\s+)?|"
    r"analyze\s+(?:the\s+)?|"
    r"describe\s+(?:the\s+)?|"
    r"explore\s+(?:the\s+)?|"
    r"compare\s+(?:the\s+)?|"
    r"examine\s+(?:the\s+)?|"
    r"investigate\s+(?:the\s+)?|"
    r"trace\s+(?:the\s+)?|"
    r"discuss\s+(?:the\s+)?|"
    r"outline\s+(?:the\s+)?"
    r")",
    re.IGNORECASE,
)
_WHAT_CAUSES_RE = re.compile(r"^what\s+causes\s+", re.IGNORECASE)
_GENERIC_TITLES = frozenset(
    {
        "interactive visual diagram",
        "interactive diagram",
        "visual diagram",
        "diagram",
        "untitled",
        "widget",
        "interactive widget",
        "system",
        "model",
        "overview",
        "explorer",
        "simulator",
    }
)
_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "their",
        "about",
        "have",
        "has",
        "how",
        "why",
        "what",
        "does",
        "when",
        "where",
        "which",
        "between",
        "through",
        "across",
        "your",
        "they",
        "them",
        "its",
        "are",
        "was",
        "were",
    }
)
_DANGLING_TAIL_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "of",
        "in",
        "on",
        "at",
        "to",
        "for",
        "by",
        "with",
        "from",
        "into",
        "and",
        "or",
        "nor",
        "but",
        "as",
        "via",
        "than",
        "that",
        "which",
        "who",
        "whose",
        "because",
        "while",
        "when",
        "where",
        "if",
    }
)
_TOPOLOGY_ORDER: dict[DiagramTopology, int] = {
    DiagramTopology.WEIGHTED_CAUSAL_DAG: 0,
    DiagramTopology.SYSTEMIC_INTERACTION_TRIAD: 1,
    DiagramTopology.DUAL_BRANCH_BIFURCATION: 2,
    DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE: 3,
}
_TOPOLOGY_LABELS: dict[DiagramTopology, str] = {
    DiagramTopology.WEIGHTED_CAUSAL_DAG: "Weighted Causal DAG",
    DiagramTopology.SYSTEMIC_INTERACTION_TRIAD: "Systemic Interaction Triad",
    DiagramTopology.DUAL_BRANCH_BIFURCATION: "Dual-Branch Bifurcation",
    DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE: "Feedback Loop State Machine",
}
_OPERATOR_LABELS: dict[FollowUpOperator, str] = {
    FollowUpOperator.MODERATOR_EXPANSION: "Moderator Expansion",
    FollowUpOperator.PHENOTYPE_BIFURCATION: "Phenotype Bifurcation",
    FollowUpOperator.MEDIATOR_MICRO_ZOOM: "Mediator Micro-Zoom",
    FollowUpOperator.COMPARATIVE_INTERVENTION: "Comparative Intervention",
}
_UNSAFE_SCHEMES = ("javascript:", "vbscript:", "data:")

_GOOGLE_FONTS_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=Google+Sans+Flex:wght@300..700&"
    "family=Google+Sans+Code:ital,wght@0,400..650;1,400&display=swap');\n"
)

_DOC_CSP_ONLINE = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src data: https://fonts.gstatic.com; "
    "img-src data: blob:; "
    "frame-src 'self' about: blob:; "
    "child-src 'self' about: blob:; "
    "form-action 'none'; "
    "base-uri 'none'; "
    "object-src 'none'"
)

_DOC_CSP_OFFLINE = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "font-src data:; "
    "img-src data: blob:; "
    "frame-src 'self' about: blob:; "
    "child-src 'self' about: blob:; "
    "form-action 'none'; "
    "base-uri 'none'; "
    "object-src 'none'"
)

_PORTAL_CSP_ONLINE = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src data: https://fonts.gstatic.com; "
    "img-src data:; "
    "frame-src 'none'; "
    "form-action 'none'; "
    "base-uri 'none'; "
    "object-src 'none'"
)

_PORTAL_CSP_OFFLINE = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "font-src data:; "
    "img-src data:; "
    "frame-src 'none'; "
    "form-action 'none'; "
    "base-uri 'none'; "
    "object-src 'none'"
)

_DARK_TOKENS = """\
  color-scheme: dark;
  --surface: #0f0f0f;
  --surface-dim: #141414;
  --surface-bright: #1c1c1c;
  --surface-container: #141414;
  --surface-container-high: #22242a;
  --surface-translucent: rgba(15, 15, 15, 0.88);
  --on-surface: #e6e6e6;
  --on-surface-variant: rgba(255, 255, 255, 0.66);
  --on-surface-low: rgba(255, 255, 255, 0.12);
  --primary: #9dd2ff;
  --accent-container: #192967;
  --error: #ff4c45;
  --outline: #9a9b9c;
  --stroke-default: #2d2f38;
  --chart-1: #9dd2ff;
  --chart-3: #50e389;
  --chart-9: #d9ceff;
  --chart-10: #ffa6d7;
  --shadow-card: 0 2px 18px rgba(0, 0, 0, 0.34);"""


class TopicEntry(BaseModel):
    """Normalized representation of one exploration topic for visual HTML compilation."""

    model_config = ConfigDict(extra="forbid")

    node_id: str
    parent_id: str | None = None
    depth: int = Field(ge=0)
    topic: str
    domain: str
    prompt: str
    answer_markdown: str
    answer_anatomy: AnswerAnatomy
    diagram_filename: str
    diagram_title: str
    topology: DiagramTopology
    flavor: ArtifactFlavor
    operator: FollowUpOperator | None = None
    bridge_statement: str | None = None
    followups: list[FollowUpSuggestion] = Field(default_factory=list)
    diagram_rel_href: str | None = None
    diagram_raw_html: str | None = None


class CollectionSummary(BaseModel):
    """Summary card metadata for one published collection under the public web root."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    title: str
    domain: str
    href: str
    topics: list[str] = Field(default_factory=list)
    prompt_count: int = Field(ge=0)
    diagram_count: int = Field(ge=0)
    root_prompt: str = ""


def _clean_whitespace(text: str) -> str:
    return " ".join(text.split()).strip()


def _trim_phrase(text: str, max_len: int = 78) -> str:
    """Trim a heading cleanly on a clause or word boundary without dangling stopwords."""
    cleaned = _clean_whitespace(text).strip(" ?!.:;-—–")
    if len(cleaned) <= max_len:
        return cleaned

    # Prefer a natural clause boundary when it preserves substantial meaning.
    for sep in (" — ", " – ", ": ", "; ", ", "):
        idx = cleaned.find(sep)
        if 24 <= idx <= max_len:
            candidate = cleaned[:idx].strip(" ?!.:;-—–")
            return _drop_dangling_tail(candidate)

    words = cleaned.split()
    kept: list[str] = []
    total = 0
    for word in words:
        added = len(word) + (1 if kept else 0)
        if total + added > max_len and len(kept) >= 3:
            break
        kept.append(word)
        total += added
    return _drop_dangling_tail(" ".join(kept))


def _drop_dangling_tail(phrase: str) -> str:
    words = phrase.split()
    while len(words) > 2 and words[-1].lower().strip(",;:-—–") in _DANGLING_TAIL_WORDS:
        words.pop()
    return " ".join(words).rstrip(",;:-—–")


def _capitalize_first(text: str) -> str:
    if not text:
        return text
    return text[0].upper() + text[1:]


def derive_topic_label(prompt: str, diagram_title: str, anatomy: AnswerAnatomy) -> str:
    """Produce a crisp, meaningful topic heading from diagram title, prompt, or anatomy."""
    raw_title = _clean_whitespace(diagram_title).strip(" ?!.:;")
    if raw_title and raw_title.lower() not in _GENERIC_TITLES:
        stripped = _TITLE_SUFFIX_RE.sub("", raw_title).strip(" :-—–")
        # Keep stripped form only if it retains >=2 substantive words (e.g. "Family-Triad System").
        substantive = [
            tok
            for tok in re.findall(r"[A-Za-z0-9]+", stripped)
            if len(tok) >= 2 and tok.lower() not in _STOPWORDS
        ]
        if stripped and stripped.lower() not in _GENERIC_TITLES and len(substantive) >= 2:
            return _trim_phrase(stripped, max_len=84)
        return _trim_phrase(raw_title, max_len=84)

    raw_prompt = _clean_whitespace(prompt).strip(" ?!.:;")
    if raw_prompt:
        if _WHAT_CAUSES_RE.match(raw_prompt):
            distilled = "Causes of " + _WHAT_CAUSES_RE.sub("", raw_prompt).strip()
        else:
            distilled = _PROMPT_LEADIN_RE.sub("", raw_prompt).strip()
        if not distilled:
            distilled = raw_prompt
        return _capitalize_first(_trim_phrase(distilled, max_len=78))

    for heading in anatomy.mechanism_headings:
        cleaned_h = _LEADING_NUM_RE.sub("", _strip_inline_markdown(heading)).strip(" ?!.:;")
        if cleaned_h:
            return _trim_phrase(cleaned_h, max_len=78)

    return "Exploration Topic"


def _tokenize_significant(text: str) -> set[str]:
    return {tok for tok in _TOKEN_RE.findall(text.lower()) if tok not in _STOPWORDS}


def _safe_href(href: str) -> str:
    trimmed = href.strip()
    if not trimmed:
        return "#"
    lowered = trimmed.lower()
    if any(lowered.startswith(scheme) for scheme in _UNSAFE_SCHEMES):
        return "#"
    return trimmed


def _encode_rel_href(rel_path: str) -> str:
    posix = rel_path.replace("\\", "/")
    if not posix.startswith(("./", "../", "/")):
        posix = f"./{posix}"
    return quote(posix, safe="/.~_-")


def _resolve_diagram_rel_href(
    *,
    filename: str,
    source_path: str | Path | None,
    base_dir: Path | None,
) -> str:
    if base_dir is not None:
        resolved_base = Path(base_dir).expanduser().resolve()
        sibling = resolved_base / filename
        if sibling.is_file():
            return _encode_rel_href(filename)
        if source_path is not None and str(source_path).strip():
            resolved_src = Path(source_path).expanduser().resolve()
            rel = os.path.relpath(resolved_src, resolved_base)
            return _encode_rel_href(rel)
    return _encode_rel_href(filename)


def _strip_header_comments(raw_html: str) -> str:
    match = HEADER_RE.match(raw_html)
    if match is None:
        return raw_html
    return raw_html[match.end() :].lstrip("\r\n")


def _load_diagram_body(
    *,
    filename: str,
    artifact_path: str | None,
    base_dir: Path | None,
) -> str | None:
    candidates: list[Path] = []
    if base_dir is not None:
        candidates.append(Path(base_dir).expanduser() / filename)
    if artifact_path and artifact_path.strip():
        candidates.append(Path(artifact_path).expanduser())
    for candidate in candidates:
        if candidate.is_file():
            return _strip_header_comments(candidate.read_text(encoding="utf-8"))
    return None


def _ordered_session_nodes(session: ExplorationSession) -> list[ExplorationNode]:
    """Return all session nodes in deterministic DFS pre-order from root."""
    if not session.nodes:
        return []

    children_map: dict[str | None, list[ExplorationNode]] = {}
    for node in session.nodes.values():
        children_map.setdefault(node.parent_id, []).append(node)
    for kids in children_map.values():
        kids.sort(key=lambda n: (n.created_at, n.node_id))

    ordered: list[ExplorationNode] = []
    visited: set[str] = set()

    def _visit(node_id: str) -> None:
        if node_id in visited or node_id not in session.nodes:
            return
        visited.add(node_id)
        node = session.nodes[node_id]
        ordered.append(node)
        for child in children_map.get(node_id, []):
            _visit(child.node_id)

    if session.root_node_id and session.root_node_id in session.nodes:
        _visit(session.root_node_id)

    for root_candidate in children_map.get(None, []):
        _visit(root_candidate.node_id)

    # Include any disconnected nodes deterministically so nothing is ever dropped.
    remaining = [n for n in session.nodes.values() if n.node_id not in visited]
    remaining.sort(key=lambda n: (n.depth, n.created_at, n.node_id))
    for orphan in remaining:
        _visit(orphan.node_id)

    return ordered


def entries_from_session(
    session: ExplorationSession,
    *,
    base_dir: Path | None = None,
    load_raw_html: bool = False,
) -> list[TopicEntry]:
    """Extract tree-ordered `TopicEntry` records from an `ExplorationSession`."""
    edge_by_target: dict[str, ExplorationEdge] = {
        edge.target_id: edge for edge in session.edges
    }
    domain = (
        session.thematic_envelope.domain
        if session.thematic_envelope is not None and session.thematic_envelope.domain.strip()
        else "Interactive Exploration"
    )

    entries: list[TopicEntry] = []
    for node in _ordered_session_nodes(session):
        edge = edge_by_target.get(node.node_id)
        operator: FollowUpOperator | None = None
        bridge_statement: str | None = None

        if edge is not None:
            operator = edge.operator
            if edge.bridge_statement.strip():
                bridge_statement = edge.bridge_statement.strip()
        if node.relation_decision is not None:
            if operator is None:
                operator = node.relation_decision.operator
            if bridge_statement is None and node.relation_decision.bridge_statement:
                trimmed_bridge = node.relation_decision.bridge_statement.strip()
                if trimmed_bridge:
                    bridge_statement = trimmed_bridge

        rel_href = _resolve_diagram_rel_href(
            filename=node.diagram_meta.filename,
            source_path=node.diagram_meta.artifact_path,
            base_dir=base_dir,
        )
        raw_html = (
            _load_diagram_body(
                filename=node.diagram_meta.filename,
                artifact_path=node.diagram_meta.artifact_path,
                base_dir=base_dir,
            )
            if load_raw_html
            else None
        )

        entries.append(
            TopicEntry(
                node_id=node.node_id,
                parent_id=node.parent_id,
                depth=node.depth,
                topic=derive_topic_label(
                    node.canonical_prompt,
                    node.diagram_meta.title,
                    node.answer_anatomy,
                ),
                domain=domain,
                prompt=node.canonical_prompt,
                answer_markdown=node.answer_markdown,
                answer_anatomy=node.answer_anatomy,
                diagram_filename=node.diagram_meta.filename,
                diagram_title=node.diagram_meta.title,
                topology=node.diagram_meta.topology,
                flavor=node.diagram_meta.flavor,
                operator=operator,
                bridge_statement=bridge_statement,
                followups=list(node.followups),
                diagram_rel_href=rel_href,
                diagram_raw_html=raw_html,
            )
        )
    return entries


def _choose_artifacts_root(
    artifacts_by_id: dict[str, ParsedArtifact],
    root_node_id: str | None,
) -> str:
    if root_node_id is not None:
        if root_node_id not in artifacts_by_id:
            found = ", ".join(sorted(artifacts_by_id))
            raise ValueError(
                f"Requested root_node_id {root_node_id!r} not found in artifacts (found: {found})"
            )
        return root_node_id

    if len(artifacts_by_id) == 1:
        return next(iter(artifacts_by_id))

    if ROOT_PSYCHOLOGY_ID in artifacts_by_id:
        return ROOT_PSYCHOLOGY_ID

    best_id = next(iter(artifacts_by_id))
    best_score = -1.0
    for nid, art in artifacts_by_id.items():
        ans_tokens = _tokenize_significant(art.answer_markdown)
        score = 1.5 if art.topology == DiagramTopology.WEIGHTED_CAUSAL_DAG else 0.0
        for other_id, other in artifacts_by_id.items():
            if other_id == nid:
                continue
            other_tokens = _tokenize_significant(other.prompt)
            if other_tokens:
                score += len(ans_tokens & other_tokens) / len(other_tokens)
        if score > best_score:
            best_score = score
            best_id = nid
    return best_id


def _infer_artifact_edge(
    root: ParsedArtifact,
    root_topic: str,
    child: ParsedArtifact,
    child_topic: str,
) -> tuple[FollowUpOperator, str]:
    if root.node_id == ROOT_PSYCHOLOGY_ID and child.node_id == FATHER_TRIAD_ID:
        return (
            FollowUpOperator.MODERATOR_EXPANSION,
            "Expands the root's paternal care buffer and absent-father vacuum caveats "
            "into an orthogonal Mother x Father systemic triad.",
        )
    if root.node_id == ROOT_PSYCHOLOGY_ID and child.node_id == BIFURCATION_ID:
        return (
            FollowUpOperator.PHENOTYPE_BIFURCATION,
            "Forks the root's grandiose vs. vulnerable adult masks across romantic and "
            "workplace arenas into a dual-branch ego-threat bifurcation diagram.",
        )

    op = {
        DiagramTopology.SYSTEMIC_INTERACTION_TRIAD: FollowUpOperator.MODERATOR_EXPANSION,
        DiagramTopology.DUAL_BRANCH_BIFURCATION: FollowUpOperator.PHENOTYPE_BIFURCATION,
        DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE: FollowUpOperator.MEDIATOR_MICRO_ZOOM,
    }.get(child.topology, FollowUpOperator.COMPARATIVE_INTERVENTION)
    return op, f"Drills down from {root_topic} into {child_topic}."


def entries_from_artifacts(
    artifacts: Sequence[ParsedArtifact],
    *,
    base_dir: Path | None = None,
    root_node_id: str | None = None,
) -> list[TopicEntry]:
    """Infer tree-ordered `TopicEntry` list from a sequence of parsed diagram part artifacts."""
    if not artifacts:
        return []

    by_id: dict[str, ParsedArtifact] = {}
    for art in artifacts:
        by_id[art.node_id] = art

    chosen_root_id = _choose_artifacts_root(by_id, root_node_id)
    root = by_id[chosen_root_id]
    domain = (
        "Developmental & Clinical Psychology"
        if chosen_root_id == ROOT_PSYCHOLOGY_ID
        else "Interactive Visual Exploration"
    )
    root_topic = derive_topic_label(root.prompt, root.title, root.answer_anatomy)

    entries: list[TopicEntry] = [
        TopicEntry(
            node_id=root.node_id,
            parent_id=None,
            depth=0,
            topic=root_topic,
            domain=domain,
            prompt=root.prompt,
            answer_markdown=root.answer_markdown,
            answer_anatomy=root.answer_anatomy,
            diagram_filename=root.filename,
            diagram_title=root.title,
            topology=root.topology,
            flavor=root.flavor,
            operator=None,
            bridge_statement=None,
            followups=[],
            diagram_rel_href=_resolve_diagram_rel_href(
                filename=root.filename,
                source_path=root.source_path,
                base_dir=base_dir,
            ),
            diagram_raw_html=root.html_body_after_comments,
        )
    ]

    children = [art for nid, art in by_id.items() if nid != chosen_root_id]
    children.sort(key=lambda a: (_TOPOLOGY_ORDER.get(a.topology, 99), a.node_id))

    for child in children:
        child_topic = derive_topic_label(child.prompt, child.title, child.answer_anatomy)
        op, bridge = _infer_artifact_edge(root, root_topic, child, child_topic)
        entries.append(
            TopicEntry(
                node_id=child.node_id,
                parent_id=root.node_id,
                depth=1,
                topic=child_topic,
                domain=domain,
                prompt=child.prompt,
                answer_markdown=child.answer_markdown,
                answer_anatomy=child.answer_anatomy,
                diagram_filename=child.filename,
                diagram_title=child.title,
                topology=child.topology,
                flavor=child.flavor,
                operator=op,
                bridge_statement=bridge,
                followups=[],
                diagram_rel_href=_resolve_diagram_rel_href(
                    filename=child.filename,
                    source_path=child.source_path,
                    base_dir=base_dir,
                ),
                diagram_raw_html=child.html_body_after_comments,
            )
        )

    return entries


def _split_answer_sections(answer_markdown: str) -> tuple[str, str, str]:
    """Split cleaned Answer Markdown into (before_prose, diagram_intro, guided_callout)."""
    lines = answer_markdown.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    hr_indices: list[int] = []
    in_fence = False
    fence_marker = ""

    for idx, line in enumerate(lines):
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker:
                in_fence = False
                fence_marker = ""
            continue
        if not in_fence and _HR_LINE_RE.match(line):
            hr_indices.append(idx)

    if len(hr_indices) >= 2:
        first_hr = hr_indices[-2]
        second_hr = hr_indices[-1]
        before = "\n".join(lines[:first_hr]).strip()
        intro = "\n".join(lines[first_hr + 1 : second_hr]).strip()
        callout = "\n".join(lines[second_hr + 1 :]).strip()
        return before, intro, callout

    if len(hr_indices) == 1:
        hr_idx = hr_indices[0]
        before = "\n".join(lines[:hr_idx]).strip()
        tail = "\n".join(lines[hr_idx + 1 :]).strip()
        paragraphs = [p.strip() for p in re.split(r"\n[ \t]*\n+", tail) if p.strip()]
        if len(paragraphs) >= 2:
            return before, paragraphs[0], "\n\n".join(paragraphs[1:])
        return before, tail, ""

    return answer_markdown.strip(), "", ""


def _render_markdown_inline_safe(text: str) -> str:
    cleaned = _clean_whitespace(clean_citation_artifacts(text))
    if not cleaned:
        return ""
    return _MARKDOWN.renderInline(cleaned)


def _strip_inline_markdown(text: str) -> str:
    cleaned = clean_citation_artifacts(text)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", cleaned)
    return _clean_whitespace(cleaned)


def _render_markdown_safe(text: str) -> str:
    if not text.strip():
        return ""
    rendered = _MARKDOWN.render(text)
    rendered = rendered.replace("<table>", '<div class="table-wrap"><table>')
    rendered = rendered.replace("</table>", "</table></div>")
    return rendered


def _font_variables(offline_html: bool) -> tuple[str, str, str]:
    if offline_html:
        return (
            "",
            "system-ui, -apple-system, 'Inter', 'Noto Sans', sans-serif",
            "'JetBrains Mono', 'Noto Sans Mono', ui-monospace, monospace",
        )
    return (
        _GOOGLE_FONTS_IMPORT,
        "'Google Sans Flex', 'Google Sans Text', 'Google Sans', "
        "system-ui, -apple-system, 'Inter', 'Noto Sans', sans-serif",
        "'Google Sans Code', 'Google Sans Mono', "
        "'JetBrains Mono', 'Noto Sans Mono', ui-monospace, monospace",
    )


def _build_document_css(*, offline_html: bool) -> str:
    font_import, ff_sans, ff_mono = _font_variables(offline_html)
    return f"""\
{font_import}:root {{
  color-scheme: light;
  --ff-sans: {ff_sans};
  --ff-mono: {ff_mono};
  --surface: #fdfcfc;
  --surface-dim: #f2f0f0;
  --surface-bright: #ffffff;
  --surface-container: #f2f0f0;
  --surface-container-high: #e6e6e6;
  --surface-translucent: rgba(253, 252, 252, 0.88);
  --on-surface: #111318;
  --on-surface-variant: rgba(17, 19, 24, 0.66);
  --on-surface-low: rgba(17, 19, 24, 0.08);
  --primary: #3186ff;
  --accent-container: #dcf1ff;
  --error: #de2d29;
  --outline: #727676;
  --stroke-default: #e3e3e3;
  --chart-1: #2575fc;
  --chart-3: #228a49;
  --chart-9: #705ec2;
  --chart-10: #c84288;
  --spacing-xs: 4px;
  --spacing-s: 8px;
  --spacing-m: 12px;
  --spacing-l: 16px;
  --spacing-xl: 24px;
  --r-m: 16px;
  --r-l: 24px;
  --r-container: 32px;
  --r-full: 999px;
  --shadow-card: 0 2px 16px rgba(0, 0, 0, 0.04);
}}
:root[data-theme="dark"] {{
{_DARK_TOKENS}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_DARK_TOKENS}
  }}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ scroll-behavior: smooth; }}
body {{
  margin: 0;
  background: var(--surface);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  font-size: 15px;
  line-height: 1.65;
  -webkit-font-smoothing: antialiased;
}}
a {{ color: var(--primary); }}
.skip-link {{
  position: absolute;
  left: -9999px;
  top: 8px;
  z-index: 200;
  padding: 8px 14px;
  border-radius: var(--r-full);
  background: var(--primary);
  color: #ffffff;
  font-weight: 600;
  text-decoration: none;
}}
.skip-link:focus {{ left: 12px; }}

/* Sticky Topbar */
.topbar {{
  position: sticky;
  top: 0;
  z-index: 100;
  background: var(--surface-translucent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--stroke-default);
}}
.topbar-inner {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 10px 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.brand {{
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-family: var(--ff-mono);
  font-size: 13px;
  color: var(--on-surface-variant);
}}
.brand-dot {{
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--primary);
  display: inline-block;
}}
.brand strong {{ color: var(--on-surface); font-weight: 600; }}
.section-nav {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}}
.nav-link {{
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  border-radius: var(--r-full);
  border: 1px solid var(--stroke-default);
  background: var(--surface-bright);
  color: var(--on-surface);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  transition: border-color 140ms ease, background-color 140ms ease;
}}
.nav-link:hover,
.nav-link.is-active {{
  background: var(--accent-container);
  border-color: var(--primary);
  color: var(--on-surface);
}}
.nav-num {{
  font-family: var(--ff-mono);
  font-size: 11px;
  color: var(--primary);
  font-weight: 700;
}}
.topbar-controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.lumi-segmented-group {{
  display: inline-flex;
  padding: 3px;
  border-radius: var(--r-full);
  background: var(--surface-container);
  border: 1px solid var(--stroke-default);
  gap: 3px;
}}
.lumi-segmented-btn {{
  padding: 5px 12px;
  border: 1px solid transparent;
  border-radius: var(--r-full);
  background: transparent;
  color: var(--on-surface-variant);
  font-family: var(--ff-sans);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}}
.lumi-segmented-btn.is-active,
.lumi-segmented-btn[aria-selected="true"] {{
  background: var(--surface-bright);
  color: var(--on-surface);
  border-color: var(--stroke-default);
  font-weight: 600;
}}
.lumi-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 32px;
  padding: 0 14px;
  border-radius: var(--r-full);
  border: 1px solid var(--stroke-default);
  background: var(--surface-bright);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease;
}}
.lumi-btn:hover {{ background: var(--surface-container-high); border-color: var(--primary); }}
.lumi-chip {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 30px;
  padding: 0 12px;
  border-radius: var(--r-full);
  border: 1px solid var(--stroke-default);
  background: var(--surface-dim);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  text-decoration: none;
  transition: background-color 140ms ease, border-color 140ms ease;
}}
.lumi-chip:hover {{ background: var(--surface-container-high); }}
.lumi-chip.is-active,
.lumi-chip[aria-pressed="true"] {{
  background: var(--accent-container);
  border-color: var(--primary);
  font-weight: 600;
}}
.lumi-btn:focus-visible,
.lumi-chip:focus-visible,
.lumi-segmented-btn:focus-visible,
.nav-link:focus-visible {{
  outline: 2px solid var(--primary);
  outline-offset: 2px;
}}

/* Main Container & Hero */
.doc-shell {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 28px 20px 72px;
  display: flex;
  flex-direction: column;
  gap: 40px;
}}
.doc-hero {{
  padding: 28px 30px;
  border-radius: var(--r-container);
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  box-shadow: var(--shadow-card);
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.eyebrow-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.pill {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: var(--r-full);
  font-family: var(--ff-mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.03em;
  background: var(--surface-dim);
  color: var(--on-surface-variant);
  border: 1px solid var(--stroke-default);
}}
.pill--primary {{
  background: var(--accent-container);
  color: var(--on-surface);
  border-color: var(--primary);
}}
.pill--chart3 {{
  border-color: var(--chart-3);
  color: var(--chart-3);
  background: transparent;
}}
.pill--chart9 {{
  border-color: var(--chart-9);
  color: var(--chart-9);
  background: transparent;
}}
.doc-title {{
  margin: 0;
  font-size: clamp(24px, 3vw, 34px);
  line-height: 1.2;
  font-weight: 450;
  letter-spacing: -0.01em;
}}
.doc-subtitle {{
  margin: 0;
  font-size: 15px;
  color: var(--on-surface-variant);
  max-width: 72ch;
}}
.hero-stats {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding-top: 4px;
}}
.stat-badge {{
  padding: 6px 14px;
  border-radius: var(--r-m);
  background: var(--surface-dim);
  font-size: 13px;
  color: var(--on-surface-variant);
}}
.stat-badge strong {{
  color: var(--on-surface);
  font-variant-numeric: tabular-nums;
}}
.topic-filter-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-top: 12px;
  border-top: 1px solid var(--stroke-default);
}}
.filter-label {{
  font-family: var(--ff-mono);
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--on-surface-variant);
  margin-right: 4px;
}}

/* Numbered Visual Sections */
.doc-section {{
  scroll-margin-top: 76px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}}
.doc-section[hidden] {{ display: none; }}
.section-header {{
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 2px solid var(--stroke-default);
}}
.section-heading-group {{
  display: flex;
  align-items: center;
  gap: 12px;
}}
.section-badge {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 36px;
  height: 36px;
  padding: 0 10px;
  border-radius: 12px;
  background: var(--accent-container);
  border: 1px solid var(--primary);
  color: var(--on-surface);
  font-family: var(--ff-mono);
  font-size: 14px;
  font-weight: 700;
}}
.section-title {{
  margin: 0;
  font-size: 22px;
  line-height: 1.25;
  font-weight: 500;
}}
.section-desc {{
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--on-surface-variant);
}}

/* Section 1: Topic Atlas Tree */
.topic-tree {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.topic-node {{
  position: relative;
  padding: 20px 22px;
  border-radius: var(--r-l);
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  box-shadow: var(--shadow-card);
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: border-color 140ms ease;
}}
.topic-node.is-focused {{
  border-color: var(--primary);
  box-shadow: 0 0 0 2px var(--accent-container);
}}
.topic-node--depth-1 {{ margin-left: 34px; }}
.topic-node--depth-2 {{ margin-left: 68px; }}
.topic-node--depth-3 {{ margin-left: 96px; }}
.topic-node--depth-4 {{ margin-left: 120px; }}
.topic-node--child::before {{
  content: "";
  position: absolute;
  left: -20px;
  top: -16px;
  width: 20px;
  height: 44px;
  border-left: 2px solid var(--primary);
  border-bottom: 2px solid var(--primary);
  border-bottom-left-radius: 10px;
  opacity: 0.7;
}}
.topic-meta-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.topic-heading {{
  margin: 0;
  font-size: 19px;
  line-height: 1.3;
  font-weight: 550;
}}
.lineage-note {{
  font-size: 13px;
  color: var(--on-surface-variant);
  padding: 8px 12px;
  border-radius: 12px;
  background: var(--surface-dim);
  border-left: 3px solid var(--primary);
}}
.lineage-note strong {{ color: var(--on-surface); }}
.topic-prompt-preview {{
  margin: 0;
  font-size: 14px;
  color: var(--on-surface-variant);
}}
.jump-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-top: 4px;
}}

/* Section 2: Prompts */
.card-stack {{
  display: flex;
  flex-direction: column;
  gap: 18px;
}}
.prompt-card,
.answer-card,
.diagram-card {{
  scroll-margin-top: 76px;
  padding: 24px 26px;
  border-radius: var(--r-l);
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  box-shadow: var(--shadow-card);
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.prompt-card[hidden],
.answer-card[hidden],
.diagram-card[hidden] {{ display: none; }}
.card-top {{
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}}
.card-title-block {{
  display: flex;
  flex-direction: column;
  gap: 6px;
}}
.card-heading {{
  margin: 0;
  font-size: 19px;
  line-height: 1.3;
  font-weight: 550;
}}
.prompt-quote {{
  margin: 0;
  padding: 16px 20px;
  border-radius: var(--r-m);
  background: var(--surface-dim);
  border-left: 4px solid var(--primary);
  font-size: 17px;
  line-height: 1.5;
  font-weight: 500;
  color: var(--on-surface);
}}
.bridge-box {{
  padding: 12px 16px;
  border-radius: var(--r-m);
  background: var(--accent-container);
  border: 1px solid var(--primary);
  font-size: 13px;
}}
.bridge-box-label {{
  font-family: var(--ff-mono);
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--primary);
  margin-bottom: 4px;
}}
.bridge-box p {{ margin: 0; }}

/* Section 3: Answers */
.outline-strip {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.outline-chip {{
  padding: 3px 10px;
  border-radius: var(--r-full);
  background: var(--surface-dim);
  font-size: 12px;
  color: var(--on-surface-variant);
}}
.answer-prose {{
  max-width: 76ch;
  font-size: 15px;
  line-height: 1.72;
  color: var(--on-surface);
}}
.answer-prose > :first-child {{ margin-top: 0; }}
.answer-prose > :last-child {{ margin-bottom: 0; }}
.answer-prose h2 {{
  margin: 26px 0 10px;
  font-size: 20px;
  line-height: 1.3;
  font-weight: 550;
}}
.answer-prose h3 {{
  margin: 20px 0 8px;
  font-size: 16px;
  line-height: 1.35;
  font-weight: 600;
}}
.answer-prose ul,
.answer-prose ol {{
  padding-left: 22px;
  margin: 10px 0 14px;
}}
.answer-prose li {{ margin-bottom: 6px; }}
.answer-prose code {{
  font-family: var(--ff-mono);
  font-size: 0.9em;
  padding: 1px 5px;
  border-radius: 6px;
  background: var(--surface-dim);
}}
.answer-prose pre {{
  padding: 14px 16px;
  border-radius: var(--r-m);
  background: var(--surface-dim);
  overflow-x: auto;
}}
.answer-prose pre code {{ padding: 0; background: transparent; }}
.table-wrap {{
  width: 100%;
  overflow-x: auto;
  margin: 18px 0;
  border-radius: var(--r-m);
  border: 1px solid var(--stroke-default);
}}
.answer-prose table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
  min-width: 520px;
}}
.answer-prose th,
.answer-prose td {{
  padding: 10px 12px;
  border-bottom: 1px solid var(--stroke-default);
  border-right: 1px solid var(--stroke-default);
  text-align: left;
  vertical-align: top;
}}
.answer-prose th:last-child,
.answer-prose td:last-child {{ border-right: 0; }}
.answer-prose tr:last-child td {{ border-bottom: 0; }}
.answer-prose th {{
  background: var(--surface-dim);
  font-weight: 600;
}}
.answer-bridge {{
  padding: 14px 18px;
  border-radius: var(--r-m);
  background: var(--surface-dim);
  color: var(--on-surface-variant);
  font-size: 14px;
}}
.answer-bridge > :first-child {{ margin-top: 0; }}
.answer-bridge > :last-child {{ margin-bottom: 0; }}
.answer-callout {{
  padding: 16px 20px;
  border-radius: var(--r-m);
  background: var(--surface-dim);
  border-left: 4px solid var(--primary);
  font-size: 14px;
}}
.callout-label {{
  font-family: var(--ff-mono);
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--primary);
  margin-bottom: 6px;
}}
.answer-callout p:first-of-type {{ margin-top: 0; }}
.answer-callout p:last-of-type {{ margin-bottom: 0; }}
.answer-followups {{
  padding: 16px 18px;
  border-radius: var(--r-m);
  background: var(--surface-dim);
  border: 1px solid var(--stroke-default);
}}
.answer-followups h4 {{
  margin: 0 0 10px;
  font-size: 13px;
  font-family: var(--ff-mono);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--on-surface-variant);
}}
.followup-list {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
}}
.followup-item {{
  padding: 10px 12px;
  border-radius: 12px;
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  font-size: 13px;
}}
.followup-item p {{ margin: 4px 0 0; color: var(--on-surface-variant); }}

/* Section 4: Diagrams */
.diagram-stage {{
  padding: 16px;
  border-radius: var(--r-container);
  background: var(--surface);
  border: 1px solid var(--stroke-default);
}}
.diagram-frame {{
  width: 100%;
  max-width: 740px;
  min-height: 540px;
  display: block;
  margin: 0 auto;
  border: 0;
  border-radius: 16px;
  background: transparent;
}}
.diagram-caption {{
  margin: 0;
  font-size: 13px;
  color: var(--on-surface-variant);
}}
.empty-state {{
  padding: 28px;
  border-radius: var(--r-l);
  background: var(--surface-dim);
  border: 1px dashed var(--outline);
  color: var(--on-surface-variant);
  text-align: center;
}}
.doc-footer {{
  margin-top: 12px;
  padding-top: 20px;
  border-top: 1px solid var(--stroke-default);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-family: var(--ff-mono);
  font-size: 12px;
  color: var(--on-surface-variant);
}}

@media (max-width: 700px) {{
  .doc-hero,
  .prompt-card,
  .answer-card,
  .diagram-card {{ padding: 18px 16px; }}
  .topic-node--depth-1 {{ margin-left: 16px; }}
  .topic-node--depth-2 {{ margin-left: 28px; }}
  .topic-node--depth-3,
  .topic-node--depth-4 {{ margin-left: 36px; }}
  .topic-node--child::before {{ left: -12px; width: 12px; }}
}}
@media (prefers-reduced-motion: reduce) {{
  html {{ scroll-behavior: auto; }}
  * {{ transition: none !important; }}
}}
@media (forced-colors: active) {{
  .lumi-btn,
  .lumi-chip,
  .nav-link,
  .lumi-segmented-btn {{
    border: 1px solid ButtonBorder;
    background: Canvas;
    color: CanvasText;
  }}
  .is-active {{
    background: Highlight;
    color: HighlightText;
    border-color: Highlight;
  }}
}}
@media print {{
  .topbar,
  .topic-filter-bar {{ display: none; }}
  .doc-section[hidden],
  .prompt-card[hidden],
  .answer-card[hidden],
  .diagram-card[hidden] {{ display: flex !important; }}
}}"""


_DOCUMENT_JS = """\
(function () {
  var THEME_KEY = 'boom:doc:theme';
  var root = document.documentElement;
  var toggleBtn = document.getElementById('theme-toggle');
  var frames = Array.prototype.slice.call(document.querySelectorAll('iframe.diagram-frame'));
  var sections = Array.prototype.slice.call(document.querySelectorAll('.doc-section'));
  var navLinks = Array.prototype.slice.call(document.querySelectorAll('.section-nav .nav-link'));
  var modeButtons = Array.prototype.slice.call(document.querySelectorAll('[data-view-mode]'));
  var topicChips = Array.prototype.slice.call(document.querySelectorAll('[data-filter-topic]'));
  var focusButtons = Array.prototype.slice.call(document.querySelectorAll('[data-focus-node]'));
  var topicNodes = Array.prototype.slice.call(
    document.querySelectorAll('.topic-node[data-node-id]')
  );
  var topicCards = Array.prototype.slice.call(
    document.querySelectorAll(
      '.prompt-card[data-node-id], .answer-card[data-node-id], .diagram-card[data-node-id]'
    )
  );

  var viewMode = 'all';
  var activeSection = 'topics';
  var activeTopic = 'all';
  var userChoseTheme = false;

  function getPreferredTheme() {
    try {
      var saved = window.localStorage.getItem(THEME_KEY);
      if (saved === 'dark' || saved === 'light') {
        userChoseTheme = true;
        return saved;
      }
    } catch (_) {}
    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
      return 'dark';
    }
    return 'light';
  }

  function postThemeToFrame(frame, theme) {
    if (!frame || !frame.contentWindow) return;
    try {
      frame.contentWindow.postMessage({ type: 'APPLY_THEME', theme: theme }, '*');
      frame.contentWindow.postMessage({ type: 'set-theme', theme: theme }, '*');
    } catch (_) {}
  }

  function broadcastTheme(theme) {
    for (var i = 0; i < frames.length; i++) {
      postThemeToFrame(frames[i], theme);
    }
  }

  function applyTheme(theme, persist) {
    if (theme !== 'dark' && theme !== 'light') return;
    root.setAttribute('data-theme', theme);
    if (toggleBtn) {
      toggleBtn.textContent = theme === 'dark' ? 'Light Mode' : 'Dark Mode';
      toggleBtn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
    }
    if (persist) {
      userChoseTheme = true;
      try { window.localStorage.setItem(THEME_KEY, theme); } catch (_) {}
    }
    broadcastTheme(theme);
  }

  function measureFallbackHeight(frame) {
    try {
      var doc = frame.contentDocument;
      if (!doc || !doc.documentElement) return;
      var target = doc.querySelector('.widget-container') || doc.body || doc.documentElement;
      var rectH =
        target && target.getBoundingClientRect ? target.getBoundingClientRect().bottom : 0;
      var scrollH = Math.max(
        doc.documentElement.scrollHeight || 0,
        doc.body ? doc.body.scrollHeight || 0 : 0,
        rectH || 0
      );
      if (scrollH > 220) {
        var clamped = Math.max(320, Math.min(4000, Math.ceil(scrollH) + 24));
        frame.style.height = clamped + 'px';
      }
    } catch (_) {}
  }

  function renderViewState() {
    for (var m = 0; m < modeButtons.length; m++) {
      var isSel = modeButtons[m].getAttribute('data-view-mode') === viewMode;
      modeButtons[m].classList.toggle('is-active', isSel);
      modeButtons[m].setAttribute('aria-selected', isSel ? 'true' : 'false');
    }
    for (var s = 0; s < sections.length; s++) {
      var secName = sections[s].getAttribute('data-section');
      sections[s].hidden = viewMode === 'focused' && secName !== activeSection;
    }
    for (var n = 0; n < navLinks.length; n++) {
      var linkSec = navLinks[n].getAttribute('data-target-section');
      var isSecActive = viewMode === 'focused' && linkSec === activeSection;
      navLinks[n].classList.toggle('is-active', isSecActive);
    }
  }

  function renderTopicFilter() {
    for (var c = 0; c < topicChips.length; c++) {
      var val = topicChips[c].getAttribute('data-filter-topic');
      var active = val === activeTopic;
      topicChips[c].classList.toggle('is-active', active);
      topicChips[c].setAttribute('aria-pressed', active ? 'true' : 'false');
    }
    for (var t = 0; t < topicNodes.length; t++) {
      var nid = topicNodes[t].getAttribute('data-node-id');
      topicNodes[t].classList.toggle('is-focused', activeTopic !== 'all' && nid === activeTopic);
    }
    for (var fbi = 0; fbi < focusButtons.length; fbi++) {
      var btnId = focusButtons[fbi].getAttribute('data-focus-node');
      var isFocused = activeTopic !== 'all' && btnId === activeTopic;
      focusButtons[fbi].classList.toggle('is-active', isFocused);
      focusButtons[fbi].setAttribute('aria-pressed', isFocused ? 'true' : 'false');
      focusButtons[fbi].textContent = isFocused ? 'Show All Topics' : 'Focus Topic';
    }
    for (var k = 0; k < topicCards.length; k++) {
      var cardId = topicCards[k].getAttribute('data-node-id');
      topicCards[k].hidden = activeTopic !== 'all' && cardId !== activeTopic;
    }
  }

  var currentTheme = getPreferredTheme();
  applyTheme(currentTheme, false);

  if (toggleBtn) {
    toggleBtn.addEventListener('click', function () {
      currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
      applyTheme(currentTheme, true);
    });
  }

  try {
    var mq = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');
    if (mq && mq.addEventListener) {
      mq.addEventListener('change', function (e) {
        if (!userChoseTheme) {
          currentTheme = e.matches ? 'dark' : 'light';
          applyTheme(currentTheme, false);
        }
      });
    }
  } catch (_) {}

  window.addEventListener('message', function (event) {
    var data = event.data;
    if (!data || typeof data !== 'object') return;
    if (
      data.type === 'widget-resize' &&
      typeof data.height === 'number' &&
      Number.isFinite(data.height)
    ) {
      for (var i = 0; i < frames.length; i++) {
        if (frames[i].contentWindow === event.source) {
          var clamped = Math.max(320, Math.min(4000, Math.ceil(data.height) + 24));
          frames[i].style.height = clamped + 'px';
          break;
        }
      }
    }
  });

  for (var f = 0; f < frames.length; f++) {
    (function (frame) {
      frame.addEventListener('load', function () {
        postThemeToFrame(frame, currentTheme);
        setTimeout(function () { postThemeToFrame(frame, currentTheme); }, 150);
        setTimeout(function () { measureFallbackHeight(frame); }, 180);
      });
    })(frames[f]);
  }

  for (var mb = 0; mb < modeButtons.length; mb++) {
    modeButtons[mb].addEventListener('click', function () {
      viewMode = this.getAttribute('data-view-mode') || 'all';
      renderViewState();
    });
  }

  for (var nl = 0; nl < navLinks.length; nl++) {
    navLinks[nl].addEventListener('click', function () {
      var targetSec = this.getAttribute('data-target-section');
      if (targetSec) {
        activeSection = targetSec;
        renderViewState();
      }
    });
  }

  for (var tc = 0; tc < topicChips.length; tc++) {
    topicChips[tc].addEventListener('click', function () {
      activeTopic = this.getAttribute('data-filter-topic') || 'all';
      renderTopicFilter();
    });
  }

  for (var fb = 0; fb < focusButtons.length; fb++) {
    focusButtons[fb].addEventListener('click', function () {
      var targetId = this.getAttribute('data-focus-node') || 'all';
      activeTopic = activeTopic === targetId ? 'all' : targetId;
      renderTopicFilter();
    });
  }

  var jumpLinks = Array.prototype.slice.call(document.querySelectorAll('[data-jump-section]'));
  for (var jl = 0; jl < jumpLinks.length; jl++) {
    jumpLinks[jl].addEventListener('click', function () {
      var sec = this.getAttribute('data-jump-section');
      var nid = this.getAttribute('data-jump-node');
      if (sec && viewMode === 'focused') {
        activeSection = sec;
        renderViewState();
      }
      if (nid && activeTopic !== 'all' && activeTopic !== nid) {
        activeTopic = 'all';
        renderTopicFilter();
      }
    });
  }

  renderViewState();
  renderTopicFilter();
})();"""


def _render_topic_atlas_section(
    entries: Sequence[TopicEntry],
    topic_by_id: dict[str, str],
) -> str:
    if not entries:
        body = '<div class="empty-state">No topics available in this exploration yet.</div>'
    else:
        items: list[str] = []
        for idx, entry in enumerate(entries, start=1):
            depth_clamped = min(entry.depth, 4)
            depth_cls = f"topic-node--depth-{depth_clamped}"
            child_cls = " topic-node--child" if entry.depth > 0 else ""
            safe_nid = html.escape(entry.node_id, quote=True)
            safe_topic = html.escape(entry.topic, quote=True)
            safe_prompt = html.escape(entry.prompt, quote=True)
            topo_label = html.escape(
                _TOPOLOGY_LABELS.get(entry.topology, entry.topology.value),
                quote=True,
            )
            depth_label = "ROOT" if entry.depth == 0 else f"DEPTH {entry.depth}"

            lineage_parts: list[str] = []
            if entry.parent_id and entry.parent_id in topic_by_id:
                parent_topic = html.escape(topic_by_id[entry.parent_id], quote=True)
                lineage_parts.append(f"<strong>Follows from:</strong> {parent_topic}")
            if entry.operator is not None:
                op_label = html.escape(
                    _OPERATOR_LABELS.get(entry.operator, entry.operator.value),
                    quote=True,
                )
                lineage_parts.append(
                    f'<span class="pill pill--chart9">{op_label}</span>'
                )
            if entry.bridge_statement:
                lineage_parts.append(html.escape(entry.bridge_statement, quote=True))

            lineage_html = (
                f'<div class="lineage-note">{" &middot; ".join(lineage_parts)}</div>'
                if lineage_parts
                else ""
            )

            items.append(
                f'<li class="topic-node {depth_cls}{child_cls}" '
                f'data-node-id="{safe_nid}" data-depth="{entry.depth}">'
                '<div class="topic-meta-row">'
                f'<span class="pill pill--primary">Topic {idx}</span>'
                f'<span class="pill">{depth_label}</span>'
                f'<span class="pill">{topo_label}</span>'
                f'<span class="pill">{safe_nid}</span>'
                "</div>"
                f'<h3 class="topic-heading">{safe_topic}</h3>'
                f"{lineage_html}"
                f'<p class="topic-prompt-preview">{safe_prompt}</p>'
                '<div class="jump-row">'
                f'<a class="lumi-chip" href="#prompt-{safe_nid}" '
                f'data-jump-section="prompts" data-jump-node="{safe_nid}">Prompt &darr;</a>'
                f'<a class="lumi-chip" href="#answer-{safe_nid}" '
                f'data-jump-section="answers" data-jump-node="{safe_nid}">Answer &darr;</a>'
                f'<a class="lumi-chip" href="#diagram-{safe_nid}" '
                f'data-jump-section="diagrams" data-jump-node="{safe_nid}">Diagram &darr;</a>'
                f'<button type="button" class="lumi-chip" data-focus-node="{safe_nid}">'
                "Focus Topic</button>"
                "</div>"
                "</li>"
            )
        body = f'<ol class="topic-tree">{"".join(items)}</ol>'

    return (
        '<section id="section-topics" class="doc-section" data-section="topics" '
        'aria-labelledby="heading-topics">'
        '<div class="section-header">'
        '<div class="section-heading-group">'
        '<span class="section-badge" aria-hidden="true">01</span>'
        "<div>"
        '<h2 id="heading-topics" class="section-title">1. Topics of the Prompts</h2>'
        '<p class="section-desc">'
        "Visual exploration tree mapping each topic, lineage branch, and causal bridge."
        "</p>"
        "</div>"
        "</div>"
        "</div>"
        f"{body}"
        "</section>"
    )


def _render_prompts_section(
    entries: Sequence[TopicEntry],
    topic_by_id: dict[str, str],
    *,
    seed_word: str | None,
) -> str:
    if not entries:
        body = '<div class="empty-state">No prompts recorded yet.</div>'
    else:
        cards: list[str] = []
        for idx, entry in enumerate(entries, start=1):
            safe_nid = html.escape(entry.node_id, quote=True)
            safe_topic = html.escape(entry.topic, quote=True)
            safe_prompt = html.escape(entry.prompt, quote=True)
            depth_label = "ROOT PROMPT" if entry.depth == 0 else f"FOLLOW-UP · DEPTH {entry.depth}"

            provenance_badges: list[str] = [
                f'<span class="pill pill--primary">Topic {idx}</span>',
                f'<span class="pill">{depth_label}</span>',
                f'<span class="pill">{safe_nid}</span>',
            ]
            if entry.depth == 0 and seed_word:
                safe_seed = html.escape(seed_word, quote=True)
                provenance_badges.append(
                    f'<span class="pill pill--chart3">Seed: {safe_seed}</span>'
                )
            if entry.operator is not None:
                op_label = html.escape(
                    _OPERATOR_LABELS.get(entry.operator, entry.operator.value),
                    quote=True,
                )
                provenance_badges.append(f'<span class="pill pill--chart9">{op_label}</span>')

            bridge_html = ""
            if entry.bridge_statement or (entry.parent_id and entry.parent_id in topic_by_id):
                parent_line = ""
                if entry.parent_id and entry.parent_id in topic_by_id:
                    safe_parent_id = html.escape(entry.parent_id, quote=True)
                    safe_parent_topic = html.escape(topic_by_id[entry.parent_id], quote=True)
                    parent_line = (
                        f'<p><strong>Parent Topic:</strong> '
                        f'<a href="#prompt-{safe_parent_id}" data-jump-section="prompts" '
                        f'data-jump-node="{safe_parent_id}">{safe_parent_topic}</a></p>'
                    )
                bridge_line = (
                    f"<p>{html.escape(entry.bridge_statement, quote=True)}</p>"
                    if entry.bridge_statement
                    else ""
                )
                bridge_html = (
                    '<div class="bridge-box" role="note">'
                    '<div class="bridge-box-label">Causal Bridge &amp; Provenance</div>'
                    f"{parent_line}{bridge_line}"
                    "</div>"
                )

            cards.append(
                f'<article id="prompt-{safe_nid}" class="prompt-card" data-node-id="{safe_nid}">'
                '<div class="card-top">'
                '<div class="card-title-block">'
                f'<div class="topic-meta-row">{"".join(provenance_badges)}</div>'
                f'<h3 class="card-heading">{safe_topic}</h3>'
                "</div>"
                '<div class="jump-row">'
                f'<a class="lumi-chip" href="#answer-{safe_nid}" '
                f'data-jump-section="answers" data-jump-node="{safe_nid}">Read Answer &darr;</a>'
                f'<a class="lumi-chip" href="#diagram-{safe_nid}" '
                f'data-jump-section="diagrams" data-jump-node="{safe_nid}">View Diagram &darr;</a>'
                "</div>"
                "</div>"
                f"{bridge_html}"
                f'<blockquote class="prompt-quote">{safe_prompt}</blockquote>'
                "</article>"
            )
        body = f'<div class="card-stack">{"".join(cards)}</div>'

    return (
        '<section id="section-prompts" class="doc-section" data-section="prompts" '
        'aria-labelledby="heading-prompts">'
        '<div class="section-header">'
        '<div class="section-heading-group">'
        '<span class="section-badge" aria-hidden="true">02</span>'
        "<div>"
        '<h2 id="heading-prompts" class="section-title">2. Prompts</h2>'
        '<p class="section-desc">'
        "Structured inquiry prompts with seed provenance and parent-to-child bridge context."
        "</p>"
        "</div>"
        "</div>"
        "</div>"
        f"{body}"
        "</section>"
    )


def _render_answers_section(entries: Sequence[TopicEntry]) -> str:
    if not entries:
        body = '<div class="empty-state">No answers recorded yet.</div>'
    else:
        cards: list[str] = []
        for idx, entry in enumerate(entries, start=1):
            safe_nid = html.escape(entry.node_id, quote=True)
            safe_topic = html.escape(entry.topic, quote=True)
            cleaned_md = clean_citation_artifacts(entry.answer_markdown)
            before_md, intro_md, callout_md = _split_answer_sections(cleaned_md)
            before_html = _render_markdown_safe(before_md)
            intro_html = _render_markdown_safe(intro_md)
            callout_html = _render_markdown_safe(callout_md)

            outline_html = ""
            if entry.answer_anatomy.mechanism_headings:
                chips = "".join(
                    f'<span class="outline-chip">'
                    f"{html.escape(_strip_inline_markdown(h), quote=True)}</span>"
                    for h in entry.answer_anatomy.mechanism_headings[:6]
                )
                outline_html = (
                    f'<div class="outline-strip" aria-label="Mechanism headings">{chips}</div>'
                )

            intro_block = (
                f'<div class="answer-bridge">{intro_html}</div>' if intro_html else ""
            )
            callout_block = (
                '<aside class="answer-callout" role="note">'
                '<div class="callout-label">Guided Diagram Exploration</div>'
                f"{callout_html}"
                "</aside>"
                if callout_html
                else ""
            )

            followups_block = ""
            if entry.followups:
                fu_items = "".join(
                    '<li class="followup-item">'
                    '<span class="pill pill--chart9">'
                    + html.escape(
                        _OPERATOR_LABELS.get(fu.operator, fu.operator.value),
                        quote=True,
                    )
                    + "</span> "
                    + f"<strong>{html.escape(fu.title, quote=True)}</strong>"
                    + f"<p>{html.escape(fu.prompt, quote=True)}</p>"
                    + "</li>"
                    for fu in entry.followups
                )
                followups_block = (
                    '<div class="answer-followups">'
                    "<h4>Suggested Drill-Down Prompts</h4>"
                    f'<ol class="followup-list">{fu_items}</ol>'
                    "</div>"
                )

            cards.append(
                f'<article id="answer-{safe_nid}" class="answer-card" data-node-id="{safe_nid}">'
                '<div class="card-top">'
                '<div class="card-title-block">'
                '<div class="topic-meta-row">'
                f'<span class="pill pill--primary">Topic {idx}</span>'
                f'<span class="pill">{entry.answer_anatomy.word_count} words</span>'
                f'<span class="pill">{safe_nid}</span>'
                "</div>"
                f'<h3 class="card-heading">{safe_topic}</h3>'
                "</div>"
                '<div class="jump-row">'
                f'<a class="lumi-chip" href="#prompt-{safe_nid}" '
                f'data-jump-section="prompts" data-jump-node="{safe_nid}">Prompt &uarr;</a>'
                f'<a class="lumi-chip" href="#diagram-{safe_nid}" '
                f'data-jump-section="diagrams" data-jump-node="{safe_nid}">'
                "Interactive Diagram &darr;</a>"
                "</div>"
                "</div>"
                f"{outline_html}"
                f'<div class="answer-prose">{before_html}</div>'
                f"{intro_block}"
                f"{callout_block}"
                f"{followups_block}"
                "</article>"
            )
        body = f'<div class="card-stack">{"".join(cards)}</div>'

    return (
        '<section id="section-answers" class="doc-section" data-section="answers" '
        'aria-labelledby="heading-answers">'
        '<div class="section-header">'
        '<div class="section-heading-group">'
        '<span class="section-badge" aria-hidden="true">03</span>'
        "<div>"
        '<h2 id="heading-answers" class="section-title">3. Answers</h2>'
        '<p class="section-desc">'
        "Editorial Markdown explanations covering vignettes, causal mechanisms, tables, "
        "and guided callouts."
        "</p>"
        "</div>"
        "</div>"
        "</div>"
        f"{body}"
        "</section>"
    )


def _render_diagrams_section(
    entries: Sequence[TopicEntry],
    *,
    embed_mode: Literal["linked", "srcdoc"],
) -> str:
    if not entries:
        body = '<div class="empty-state">No interactive diagrams available yet.</div>'
    else:
        cards: list[str] = []
        for idx, entry in enumerate(entries, start=1):
            safe_nid = html.escape(entry.node_id, quote=True)
            safe_topic = html.escape(entry.topic, quote=True)
            safe_diag_title = html.escape(entry.diagram_title, quote=True)
            safe_flavor = html.escape(entry.flavor.value, quote=True)
            topo_label = html.escape(
                _TOPOLOGY_LABELS.get(entry.topology, entry.topology.value),
                quote=True,
            )

            if embed_mode == "srcdoc":
                if entry.diagram_raw_html is None:
                    raise ValueError(
                        f"TopicEntry {entry.node_id!r} is missing diagram_raw_html "
                        "required for embed_mode='srcdoc'"
                    )
                escaped_srcdoc = html.escape(entry.diagram_raw_html, quote=True)
                iframe_source_attr = f'srcdoc="{escaped_srcdoc}"'
                part_action_html = '<span class="pill pill--chart3">Embedded Inline (srcdoc)</span>'
            else:
                rel_href = entry.diagram_rel_href or _encode_rel_href(entry.diagram_filename)
                safe_rel = html.escape(_safe_href(rel_href), quote=True)
                iframe_source_attr = f'src="{safe_rel}"'
                part_action_html = (
                    f'<a class="lumi-btn" href="{safe_rel}" target="_blank" '
                    f'rel="noopener noreferrer">Open Diagram Part &nearr;</a>'
                )

            caption_text = entry.answer_anatomy.diagram_intro_bridge.strip() or entry.prompt
            caption_html = _render_markdown_inline_safe(caption_text)

            cards.append(
                f'<article id="diagram-{safe_nid}" class="diagram-card" data-node-id="{safe_nid}">'
                '<div class="card-top">'
                '<div class="card-title-block">'
                '<div class="topic-meta-row">'
                f'<span class="pill pill--primary">Topic {idx}</span>'
                f'<span class="pill">{topo_label}</span>'
                f'<span class="pill">{safe_flavor}</span>'
                f'<span class="pill">{safe_nid}</span>'
                "</div>"
                f'<h3 class="card-heading">{safe_diag_title}</h3>'
                "</div>"
                '<div class="jump-row">'
                f"{part_action_html}"
                f'<a class="lumi-chip" href="#prompt-{safe_nid}" '
                f'data-jump-section="prompts" data-jump-node="{safe_nid}">Prompt &uarr;</a>'
                f'<a class="lumi-chip" href="#answer-{safe_nid}" '
                f'data-jump-section="answers" data-jump-node="{safe_nid}">Answer &uarr;</a>'
                "</div>"
                "</div>"
                '<div class="diagram-stage">'
                f'<iframe class="diagram-frame" id="frame-{safe_nid}" '
                f'data-node-id="{safe_nid}" data-flavor="{safe_flavor}" '
                f'title="{safe_diag_title}" {iframe_source_attr} '
                'sandbox="allow-scripts allow-same-origin" loading="eager"></iframe>'
                "</div>"
                f'<p class="diagram-caption"><strong>{safe_topic}:</strong> {caption_html}</p>'
                "</article>"
            )
        body = f'<div class="card-stack">{"".join(cards)}</div>'

    return (
        '<section id="section-diagrams" class="doc-section" data-section="diagrams" '
        'aria-labelledby="heading-diagrams">'
        '<div class="section-header">'
        '<div class="section-heading-group">'
        '<span class="section-badge" aria-hidden="true">04</span>'
        "<div>"
        '<h2 id="heading-diagrams" class="section-title">4. Diagrams</h2>'
        '<p class="section-desc">'
        "Interactive visual diagram parts with automatic height resizing and live "
        "light/dark theme sync."
        "</p>"
        "</div>"
        "</div>"
        "</div>"
        f"{body}"
        "</section>"
    )


def render_visual_document(
    entries: Sequence[TopicEntry],
    *,
    title: str | None = None,
    domain: str | None = None,
    seed_word: str | None = None,
    embed_mode: Literal["linked", "srcdoc"] = "linked",
    offline_html: bool = False,
) -> str:
    """Compile a standalone 4-section Luminous HTML5 document for an exploration."""
    if embed_mode not in ("linked", "srcdoc"):
        raise ValueError(f"Unsupported embed_mode {embed_mode!r}; expected 'linked' or 'srcdoc'")

    entry_list = list(entries)
    resolved_domain = domain or (
        entry_list[0].domain if entry_list else "Interactive Visual Exploration"
    )
    resolved_title = title or (
        f"{entry_list[0].topic} — Visual Exploration"
        if entry_list
        else "HTML Boom — Visual Exploration"
    )
    max_depth = max((e.depth for e in entry_list), default=0)
    topic_by_id = {e.node_id: e.topic for e in entry_list}

    csp = _DOC_CSP_OFFLINE if offline_html else _DOC_CSP_ONLINE
    doc_css = _build_document_css(offline_html=offline_html)

    safe_title = html.escape(resolved_title, quote=True)
    safe_domain = html.escape(resolved_domain, quote=True)
    seed_pill = (
        f'<span class="pill pill--chart3">Seed: {html.escape(seed_word, quote=True)}</span>'
        if seed_word
        else ""
    )
    embed_pill = (
        '<span class="pill">Mode: Self-Contained (srcdoc)</span>'
        if embed_mode == "srcdoc"
        else '<span class="pill">Mode: Linked Diagram Parts</span>'
    )

    filter_bar_html = ""
    if len(entry_list) > 1:
        filter_chips = [
            f'<button type="button" class="lumi-chip is-active" '
            f'data-filter-topic="all" aria-pressed="true">'
            f"All Topics ({len(entry_list)})</button>"
        ]
        for idx, entry in enumerate(entry_list, start=1):
            safe_nid = html.escape(entry.node_id, quote=True)
            short_label = html.escape(_trim_phrase(entry.topic, max_len=44), quote=True)
            filter_chips.append(
                f'<button type="button" class="lumi-chip" '
                f'data-filter-topic="{safe_nid}" aria-pressed="false">'
                f"{idx}. {short_label}</button>"
            )
        filter_bar_html = (
            '<div class="topic-filter-bar" role="group" aria-label="Filter by topic">'
            '<span class="filter-label">Topic Filter</span>'
            f'{"".join(filter_chips)}'
            "</div>"
        )

    sec_topics = _render_topic_atlas_section(entry_list, topic_by_id)
    sec_prompts = _render_prompts_section(entry_list, topic_by_id, seed_word=seed_word)
    sec_answers = _render_answers_section(entry_list)
    sec_diagrams = _render_diagrams_section(entry_list, embed_mode=embed_mode)

    count = len(entry_list)
    return f"""<!DOCTYPE html>
<html lang="en" data-boom-doc="visual_v1" data-embed-mode="{embed_mode}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<title>{safe_title}</title>
<style id="boom-doc-style">
{doc_css}
</style>
</head>
<body>
<a class="skip-link" href="#main-content">Skip to content</a>

<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <span class="brand-dot" aria-hidden="true"></span>
      <strong>boom-drill</strong> &middot; <span>{safe_domain}</span>
    </div>
    <nav class="section-nav" aria-label="Document sections">
      <a class="nav-link" href="#section-topics" data-target-section="topics">
        <span class="nav-num">1</span> Topics
      </a>
      <a class="nav-link" href="#section-prompts" data-target-section="prompts">
        <span class="nav-num">2</span> Prompts
      </a>
      <a class="nav-link" href="#section-answers" data-target-section="answers">
        <span class="nav-num">3</span> Answers
      </a>
      <a class="nav-link" href="#section-diagrams" data-target-section="diagrams">
        <span class="nav-num">4</span> Diagrams
      </a>
    </nav>
    <div class="topbar-controls">
      <div class="lumi-segmented-group" role="tablist" aria-label="View mode">
        <button type="button" class="lumi-segmented-btn is-active" role="tab"
                data-view-mode="all" aria-selected="true">All 4 Sections</button>
        <button type="button" class="lumi-segmented-btn" role="tab"
                data-view-mode="focused" aria-selected="false">Focused Section</button>
      </div>
      <button id="theme-toggle" class="lumi-btn" type="button"
              aria-label="Toggle color theme" aria-pressed="false">
        Dark Mode
      </button>
    </div>
  </div>
</header>

<main id="main-content" class="doc-shell">
  <section class="doc-hero" aria-label="Exploration overview">
    <div class="eyebrow-row">
      <span class="pill pill--primary">{safe_domain}</span>
      {seed_pill}
      {embed_pill}
    </div>
    <h1 class="doc-title">{safe_title}</h1>
    <p class="doc-subtitle">
      Organized in four structured visual views: <strong>1. Topics of the Prompts</strong>,
      <strong>2. Prompts</strong>, <strong>3. Answers</strong>, and <strong>4. Diagrams</strong>.
    </p>
    <div class="hero-stats">
      <div class="stat-badge"><strong>{count}</strong> Topics</div>
      <div class="stat-badge"><strong>{count}</strong> Prompts</div>
      <div class="stat-badge"><strong>{count}</strong> Answers</div>
      <div class="stat-badge"><strong>{count}</strong> Diagrams</div>
      <div class="stat-badge">Max Depth <strong>{max_depth}</strong></div>
    </div>
    {filter_bar_html}
  </section>

  {sec_topics}

  {sec_prompts}

  {sec_answers}

  {sec_diagrams}

  <footer class="doc-footer">
    <span>Compiled by boom-drill &middot; Luminous Visual Document</span>
    <span>{count} diagram parts &middot; {embed_mode} mode</span>
  </footer>
</main>

<script id="boom-doc-runtime">
{_DOCUMENT_JS}
</script>
</body>
</html>
"""


def render_session_document(
    session: ExplorationSession,
    *,
    base_dir: Path | None = None,
    embed_mode: Literal["linked", "srcdoc"] = "linked",
    title: str | None = None,
    offline_html: bool = False,
) -> str:
    """Compile a standalone visual HTML5 document directly from an `ExplorationSession`."""
    entries = entries_from_session(
        session,
        base_dir=base_dir,
        load_raw_html=(embed_mode == "srcdoc"),
    )
    env = session.thematic_envelope
    domain = env.domain if env is not None else None
    seed_word = env.seed_word if env is not None else None
    return render_visual_document(
        entries,
        title=title,
        domain=domain,
        seed_word=seed_word,
        embed_mode=embed_mode,
        offline_html=offline_html,
    )


def render_artifacts_document(
    artifacts: Sequence[ParsedArtifact],
    *,
    base_dir: Path | None = None,
    embed_mode: Literal["linked", "srcdoc"] = "linked",
    title: str | None = None,
    root_node_id: str | None = None,
    offline_html: bool = False,
) -> str:
    """Compile a standalone visual HTML5 document from parsed diagram part artifacts."""
    entries = entries_from_artifacts(
        artifacts,
        base_dir=base_dir,
        root_node_id=root_node_id,
    )
    domain = entries[0].domain if entries else None
    return render_visual_document(
        entries,
        title=title,
        domain=domain,
        seed_word=None,
        embed_mode=embed_mode,
        offline_html=offline_html,
    )


def _build_portal_css(*, offline_html: bool) -> str:
    font_import, ff_sans, ff_mono = _font_variables(offline_html)
    return f"""\
{font_import}:root {{
  color-scheme: light;
  --ff-sans: {ff_sans};
  --ff-mono: {ff_mono};
  --surface: #fdfcfc;
  --surface-dim: #f2f0f0;
  --surface-bright: #ffffff;
  --surface-container: #f2f0f0;
  --surface-container-high: #e6e6e6;
  --surface-translucent: rgba(253, 252, 252, 0.88);
  --on-surface: #111318;
  --on-surface-variant: rgba(17, 19, 24, 0.66);
  --on-surface-low: rgba(17, 19, 24, 0.08);
  --primary: #3186ff;
  --accent-container: #dcf1ff;
  --error: #de2d29;
  --outline: #727676;
  --stroke-default: #e3e3e3;
  --chart-1: #2575fc;
  --chart-3: #228a49;
  --chart-9: #705ec2;
  --chart-10: #c84288;
  --r-m: 16px;
  --r-l: 24px;
  --r-container: 32px;
  --r-full: 999px;
  --shadow-card: 0 2px 16px rgba(0, 0, 0, 0.04);
}}
:root[data-theme="dark"] {{
{_DARK_TOKENS}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_DARK_TOKENS}
  }}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--surface);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  font-size: 15px;
  line-height: 1.6;
  -webkit-font-smoothing: antialiased;
}}
a {{ color: var(--primary); }}
.portal-topbar {{
  position: sticky;
  top: 0;
  z-index: 50;
  background: var(--surface-translucent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--stroke-default);
}}
.portal-topbar-inner {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 12px 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}}
.portal-brand {{
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-family: var(--ff-mono);
  font-size: 13px;
  color: var(--on-surface-variant);
}}
.brand-dot {{
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--primary);
}}
.portal-brand strong {{ color: var(--on-surface); }}
.lumi-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 34px;
  padding: 0 16px;
  border-radius: var(--r-full);
  border: 1px solid var(--stroke-default);
  background: var(--surface-bright);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
}}
.lumi-btn:hover {{ background: var(--surface-container-high); border-color: var(--primary); }}
.lumi-btn--primary {{
  background: var(--accent-container);
  border-color: var(--primary);
  font-weight: 600;
}}
.lumi-btn:focus-visible,
.search-input:focus-visible {{
  outline: 2px solid var(--primary);
  outline-offset: 2px;
}}
.portal-shell {{
  max-width: 1080px;
  margin: 0 auto;
  padding: 32px 20px 72px;
  display: flex;
  flex-direction: column;
  gap: 28px;
}}
.portal-hero {{
  padding: 30px;
  border-radius: var(--r-container);
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  box-shadow: var(--shadow-card);
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.eyebrow-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.pill {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: var(--r-full);
  font-family: var(--ff-mono);
  font-size: 11px;
  font-weight: 600;
  background: var(--surface-dim);
  color: var(--on-surface-variant);
  border: 1px solid var(--stroke-default);
}}
.pill--primary {{
  background: var(--accent-container);
  color: var(--on-surface);
  border-color: var(--primary);
}}
.portal-title {{
  margin: 0;
  font-size: clamp(26px, 3.2vw, 36px);
  line-height: 1.2;
  font-weight: 450;
}}
.portal-desc {{
  margin: 0;
  color: var(--on-surface-variant);
  max-width: 70ch;
}}
.stats-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}}
.stat-badge {{
  padding: 6px 14px;
  border-radius: var(--r-m);
  background: var(--surface-dim);
  font-size: 13px;
  color: var(--on-surface-variant);
}}
.stat-badge strong {{ color: var(--on-surface); font-variant-numeric: tabular-nums; }}
.search-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding-top: 6px;
}}
.search-input {{
  flex: 1 1 260px;
  max-width: 440px;
  min-height: 38px;
  padding: 0 16px;
  border-radius: var(--r-full);
  border: 1px solid var(--stroke-default);
  background: var(--surface-dim);
  color: var(--on-surface);
  font-family: var(--ff-sans);
  font-size: 14px;
}}
.collections-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(310px, 1fr));
  gap: 20px;
}}
.collection-card {{
  padding: 24px;
  border-radius: var(--r-l);
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  box-shadow: var(--shadow-card);
  display: flex;
  flex-direction: column;
  gap: 12px;
  transition: border-color 140ms ease;
}}
.collection-card:hover {{ border-color: var(--primary); }}
.collection-card[hidden] {{ display: none; }}
.collection-title {{
  margin: 0;
  font-size: 20px;
  line-height: 1.3;
  font-weight: 550;
}}
.collection-title a {{
  color: var(--on-surface);
  text-decoration: none;
}}
.collection-title a:hover {{ color: var(--primary); }}
.collection-prompt {{
  margin: 0;
  font-size: 14px;
  color: var(--on-surface-variant);
}}
.topic-pills {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.topic-pill {{
  padding: 4px 10px;
  border-radius: var(--r-full);
  background: var(--surface-dim);
  font-size: 12px;
  color: var(--on-surface);
}}
.card-footer {{
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--stroke-default);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.card-counts {{
  font-family: var(--ff-mono);
  font-size: 12px;
  color: var(--on-surface-variant);
}}
.empty-state {{
  padding: 32px;
  border-radius: var(--r-l);
  background: var(--surface-dim);
  border: 1px dashed var(--outline);
  color: var(--on-surface-variant);
  text-align: center;
}}
.portal-footer {{
  padding-top: 18px;
  border-top: 1px solid var(--stroke-default);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-family: var(--ff-mono);
  font-size: 12px;
  color: var(--on-surface-variant);
}}"""


_PORTAL_JS = """\
(function () {
  var THEME_KEY = 'boom:doc:theme';
  var root = document.documentElement;
  var toggleBtn = document.getElementById('theme-toggle');
  var searchInput = document.getElementById('collection-search');
  var cards = Array.prototype.slice.call(document.querySelectorAll('.collection-card'));
  var emptySearch = document.getElementById('search-empty');
  var userChoseTheme = false;

  function getPreferredTheme() {
    try {
      var saved = window.localStorage.getItem(THEME_KEY);
      if (saved === 'dark' || saved === 'light') {
        userChoseTheme = true;
        return saved;
      }
    } catch (_) {}
    if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) {
      return 'dark';
    }
    return 'light';
  }

  function applyTheme(theme, persist) {
    if (theme !== 'dark' && theme !== 'light') return;
    root.setAttribute('data-theme', theme);
    if (toggleBtn) {
      toggleBtn.textContent = theme === 'dark' ? 'Light Mode' : 'Dark Mode';
      toggleBtn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
    }
    if (persist) {
      userChoseTheme = true;
      try { window.localStorage.setItem(THEME_KEY, theme); } catch (_) {}
    }
  }

  var currentTheme = getPreferredTheme();
  applyTheme(currentTheme, false);

  if (toggleBtn) {
    toggleBtn.addEventListener('click', function () {
      currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
      applyTheme(currentTheme, true);
    });
  }

  try {
    var mq = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');
    if (mq && mq.addEventListener) {
      mq.addEventListener('change', function (e) {
        if (!userChoseTheme) {
          currentTheme = e.matches ? 'dark' : 'light';
          applyTheme(currentTheme, false);
        }
      });
    }
  } catch (_) {}

  if (searchInput && cards.length > 0) {
    searchInput.addEventListener('input', function () {
      var q = (searchInput.value || '').trim().toLowerCase();
      var visible = 0;
      for (var i = 0; i < cards.length; i++) {
        var hay = (cards[i].getAttribute('data-search') || '').toLowerCase();
        var match = !q || hay.indexOf(q) !== -1;
        cards[i].hidden = !match;
        if (match) visible += 1;
      }
      if (emptySearch) {
        emptySearch.hidden = visible > 0;
      }
    });
  }
})();"""


def render_public_root_index(
    collections: Sequence[CollectionSummary],
    *,
    site_title: str = "HTML Boom — Visual Explorations",
    base_url: str | None = None,
    offline_html: bool = False,
) -> str:
    """Render the static public root portal (`public/index.html`) cataloging collections."""
    col_list = list(collections)
    csp = _PORTAL_CSP_OFFLINE if offline_html else _PORTAL_CSP_ONLINE
    css = _build_portal_css(offline_html=offline_html)
    safe_site_title = html.escape(site_title, quote=True)

    total_collections = len(col_list)
    total_prompts = sum(c.prompt_count for c in col_list)
    total_diagrams = sum(c.diagram_count for c in col_list)
    total_topics = sum(len(c.topics) for c in col_list)

    base_url_pill = ""
    if base_url and base_url.strip():
        clean_url = base_url.strip()
        safe_url = html.escape(clean_url, quote=True)
        if clean_url.lower().startswith(("http://", "https://")):
            base_url_pill = (
                f'<a class="pill" href="{safe_url}" rel="noopener noreferrer">{safe_url}</a>'
            )
        else:
            base_url_pill = f'<span class="pill">{safe_url}</span>'

    if not col_list:
        grid_html = (
            '<div class="empty-state">'
            "No collections have been published to this public root yet. "
            "Run <code>boom publish &lt;target&gt; --public-root public</code> to add one."
            "</div>"
        )
        search_html = ""
    else:
        cards: list[str] = []
        for col in col_list:
            safe_slug = html.escape(col.slug, quote=True)
            safe_title = html.escape(col.title, quote=True)
            safe_domain = html.escape(col.domain, quote=True)
            safe_href = html.escape(_safe_href(col.href), quote=True)
            search_blob = html.escape(
                " ".join([col.slug, col.title, col.domain, col.root_prompt, *col.topics]),
                quote=True,
            )

            prompt_html = (
                f'<p class="collection-prompt">{html.escape(col.root_prompt, quote=True)}</p>'
                if col.root_prompt.strip()
                else ""
            )
            topics_html = ""
            if col.topics:
                pills = "".join(
                    f'<li class="topic-pill">{html.escape(topic, quote=True)}</li>'
                    for topic in col.topics
                )
                topics_html = f'<ul class="topic-pills" aria-label="Topics">{pills}</ul>'

            cards.append(
                f'<article class="collection-card" data-slug="{safe_slug}" '
                f'data-search="{search_blob}">'
                '<div class="eyebrow-row">'
                f'<span class="pill pill--primary">{safe_domain}</span>'
                f'<span class="pill">/{safe_slug}/</span>'
                "</div>"
                f'<h2 class="collection-title"><a href="{safe_href}">{safe_title}</a></h2>'
                f"{prompt_html}"
                f"{topics_html}"
                '<div class="card-footer">'
                f'<span class="card-counts">{col.prompt_count} prompts &middot; '
                f"{col.diagram_count} diagrams</span>"
                f'<a class="lumi-btn lumi-btn--primary" href="{safe_href}">'
                "Open Exploration &rarr;</a>"
                "</div>"
                "</article>"
            )
        grid_html = (
            f'<section class="collections-grid" aria-label="Published collections">'
            f'{"".join(cards)}'
            "</section>"
            '<div id="search-empty" class="empty-state" hidden>'
            "No published collections match that filter."
            "</div>"
        )
        search_html = (
            '<div class="search-bar">'
            '<input id="collection-search" class="search-input" type="search" '
            'placeholder="Filter collections by topic, domain, or slug..." '
            'aria-label="Filter collections">'
            "</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="en" data-boom-portal="public_root_v1">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<title>{safe_site_title}</title>
<style id="boom-portal-style">
{css}
</style>
</head>
<body>
<header class="portal-topbar">
  <div class="portal-topbar-inner">
    <div class="portal-brand">
      <span class="brand-dot" aria-hidden="true"></span>
      <strong>HTML Boom</strong> &middot; <span>Public Visual Portal</span>
    </div>
    <button id="theme-toggle" class="lumi-btn" type="button"
            aria-label="Toggle color theme" aria-pressed="false">
      Dark Mode
    </button>
  </div>
</header>

<main class="portal-shell">
  <section class="portal-hero" aria-label="Portal overview">
    <div class="eyebrow-row">
      <span class="pill pill--primary">Published Collections</span>
      {base_url_pill}
    </div>
    <h1 class="portal-title">{safe_site_title}</h1>
    <p class="portal-desc">
      Browse interactive causal explorations organized by Topics of the Prompts, Prompts,
      Answers, and theme-synced interactive Diagrams.
    </p>
    <div class="stats-row">
      <div class="stat-badge"><strong>{total_collections}</strong> Collections</div>
      <div class="stat-badge"><strong>{total_topics}</strong> Topics</div>
      <div class="stat-badge"><strong>{total_prompts}</strong> Prompts</div>
      <div class="stat-badge"><strong>{total_diagrams}</strong> Interactive Diagrams</div>
    </div>
    {search_html}
  </section>

  {grid_html}

  <footer class="portal-footer">
    <span>HTML Boom &middot; Static Web Server Public Root</span>
    <span>{total_collections} collections &middot; {total_diagrams} diagram parts</span>
  </footer>
</main>

<script id="boom-portal-runtime">
{_PORTAL_JS}
</script>
</body>
</html>
"""


__all__ = [
    "CollectionSummary",
    "TopicEntry",
    "derive_topic_label",
    "entries_from_artifacts",
    "entries_from_session",
    "render_artifacts_document",
    "render_public_root_index",
    "render_session_document",
    "render_visual_document",
]
