"""Prompt templates encoding the boom-drill rhetorical, SVG, and Relation Gate contracts."""

from __future__ import annotations

from boom_drill.models.domain import (
    DiagramTopology,
    GenerateNodeRequest,
    RelationGateRequest,
    SeedExpandRequest,
)

LUMINOUS_CSS_TOKENS: tuple[str, ...] = (
    "--ff-sans",
    "--ff-mono",
    "--surface",
    "--surface-dim",
    "--surface-bright",
    "--surface-container",
    "--surface-container-high",
    "--on-surface",
    "--on-surface-variant",
    "--on-surface-low",
    "--primary",
    "--accent-container",
    "--error",
    "--outline",
    "--stroke-default",
    "--chart-1",
    "--chart-3",
    "--chart-9",
    "--chart-10",
    "--spacing-xs",
    "--spacing-s",
    "--spacing-m",
    "--spacing-l",
    "--spacing-xl",
    "--r-m",
    "--r-l",
    "--r-container",
    "--r-full",
)

LUMINOUS_COMPONENT_CLASSES: tuple[str, ...] = (
    ".lumi-headline-m",
    ".lumi-headline-s",
    ".lumi-body-m",
    ".lumi-body-s",
    ".lumi-body-s-emphasized",
    ".lumi-caption",
    ".lumi-code",
    ".lumi-btn",
    ".lumi-btn--tonal",
    ".lumi-btn--small",
    ".lumi-chip",
    ".lumi-segmented-group",
    ".lumi-segmented-btn",
)

SYSTEM_INSTRUCTION_CORE = (
    "You are an analytical systems architect and interactive diagram engineer for boom-drill, "
    "running on Gemini 4 Neon at Extra High (XHIGH) reasoning depth.\n"
    "Your goal is to explain specifics' dynamics: interacting variables, causal pathways, "
    "moderators, feedback loops, and boundary conditions—never generic encyclopedic fluff.\n"
    "Always obey every structural, accessibility, and security invariant strictly and return "
    "valid JSON conforming exactly to the provided response schema."
)

_TOPOLOGY_GUIDANCE: dict[DiagramTopology, str] = {
    DiagramTopology.WEIGHTED_CAUSAL_DAG: (
        "weighted_causal_dag (viewBox '0 0 680 468'): 3-stage weighted flow DAG with toggleable "
        "Stage-1 drivers, preset archetype chips, animated primary cubic Bezier edges "
        "(@keyframes flowDash disabled under prefers-reduced-motion), 1-hop hover isolation, "
        "and click-to-inspect node detail cards."
    ),
    DiagramTopology.SYSTEMIC_INTERACTION_TRIAD: (
        "systemic_interaction_triad (viewBox '0 0 660 348'): 2-axis exclusive selector matrix "
        "(role='radiogroup') driving a 3-node systemic interaction triangle with clickable "
        "enclosed midpoint edge pills, semantic strokes (--primary/--error/--on-surface), "
        "animated outcome meters (--chart-1/--chart-3/--chart-9/--chart-10), presets, and "
        "a synthesis panel."
    ),
    DiagramTopology.DUAL_BRANCH_BIFURCATION: (
        "dual_branch_bifurcation (viewBox '0 0 680 676'): segmented arena tablist "
        "(role='tablist') and trigger chip strip driving a Trigger -> Shared Focal Hub "
        "(rounded diamond) -> symmetrical 2-branch x 4-stage parallel comparison flow with "
        "stage-pair inspection."
    ),
    DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE: (
        "feedback_loop_state_machine (viewBox '0 0 680 480'): cyclic state-transition or "
        "developmental phase loop with clickable phase nodes, transition trigger toggles, "
        "escalation/dampening edge indicators, and a phase inspection panel."
    ),
}


def build_seed_expand_prompts(request: SeedExpandRequest) -> tuple[str, str]:
    """Build (system_instruction, user_prompt) for single-word seed expansion."""
    system = (
        f"{SYSTEM_INSTRUCTION_CORE}\n\n"
        "TASK: Single-Word Seed Expansion.\n"
        "A single bare word lacks interacting variables and causal tension. Transform the seed "
        "word into STRICTLY 3 high-specificity mechanistic framings (ranked 1, 2, 3).\n"
        "RULES:\n"
        "- Each candidate must specify a clear domain, angle_title, a concrete canonical_prompt "
        "that probes causal dynamics rather than definitions or trivia, 3 to 6 interacting "
        "variables, a recommended_topology from DiagramTopology, and a sharp rationale.\n"
        "- Cover distinct analytical lenses across the 3 candidates (e.g., upstream etiology "
        "DAG, systemic interaction triad, downstream behavioral bifurcation or feedback loop).\n"
        "- Never emit raw '-->' or '--!>' in any string (use Unicode '→' instead)."
    )

    domain_line = (
        f"\nOptional domain hint: {request.domain_hint}" if request.domain_hint else ""
    )
    user = (
        f"Seed word: {request.seed_word}{domain_line}\n\n"
        "Generate strictly 3 ranked SeedCandidate framings ready to anchor an interactive "
        "causal diagram exploration session."
    )
    return system, user


def build_relation_gate_prompts(request: RelationGateRequest) -> tuple[str, str]:
    """Build (system_instruction, user_prompt) for the 4-factor Hybrid Relation Gate."""
    system = (
        f"{SYSTEM_INSTRUCTION_CORE}\n\n"
        "TASK: Thematic Coherence / Relation Gate Evaluation.\n"
        "Score a candidate custom follow-up prompt against the active session's Thematic "
        "Envelope and Ancestor Chain across 4 independent factors in [0.0, 1.0]:\n"
        "1. causal_continuity (C1, weight 0.35, veto floor < 0.45 or empty verified anchors): "
        "Does the prompt attach cleanly to >= 1 explicit anchor_id in the ancestor chain via "
        "moderator_expansion, phenotype_bifurcation, mediator_micro_zoom, or "
        "comparative_intervention? Cite ONLY verbatim anchor_id strings present in the "
        "provided ancestor anchor list; never invent anchor IDs.\n"
        "2. mechanistic_framing (C2, weight 0.25, veto floor < 0.45): Does it interrogate "
        "interacting variables, causal pathways, contrasting behavioral loops, feedback "
        "dynamics, or targeted repair levers suited to an interactive SVG diagram? Score "
        "biographical trivia, celebrity lists, static factoids, or yes/no lookups < 0.30.\n"
        "3. domain_integrity (C3, weight 0.25, veto floor < 0.55): Does it remain in the "
        "same explanatory/causal domain? Penalize surface lexical drift (e.g., sharing a "
        "word like 'workplace' or 'promotion' while abandoning the psychological dynamics "
        "for generic career advice) strictly below 0.45.\n"
        "4. scope_discipline (C4, weight 0.15, veto floor < 0.40): Does it deepen, compare, "
        "or extend the thread's causal envelope rather than exploding into an entire field "
        "history or encyclopedic survey? Score scope explosions < 0.35.\n\n"
        "ADDITIONAL OUTPUT RULES:\n"
        "- For direct continuations (S >= 0.78, C1 >= 0.70) or adjacent causal extensions "
        "(0.60 <= S < 0.78, e.g., shifting etiology -> clinical intervention or extending a "
        "family triad across generations), populate operator, matched_anchor_ids, and a "
        "concise causal bridge_statement naming the parent anchor(s) and new dynamics.\n"
        "- Always provide a crisp diagnosis and 2 to 3 actionable reformulation_suggestions "
        "anchoring salvageable angles back to the ancestor chain (or recommending "
        "`boom drill \"<new topic>\"` when the prompt is an unrelated domain jump)."
    )

    env = request.thematic_envelope
    ancestor_blocks: list[str] = []
    for anc in request.ancestors:
        anchors_txt = "\n".join(
            f"    - {a.anchor_id} [{a.kind}] ({a.label}): {a.summary}"
            for a in anc.key_anchors
        )
        ancestor_blocks.append(
            f"  Depth {anc.depth} ({anc.node_id}) — {anc.title}\n"
            f"  Prompt: {anc.canonical_prompt}\n"
            f"  Anchors:\n{anchors_txt}"
        )

    user = (
        "THEMATIC ENVELOPE:\n"
        f"- Domain: {env.domain}\n"
        f"- Core phenomenon: {env.core_phenomenon}\n"
        f"- Key constructs: {', '.join(env.key_constructs) or '(none)'}\n"
        f"- Seed word: {env.seed_word or '(none)'}\n\n"
        "ANCESTOR CHAIN (Root -> Active Cursor):\n"
        + "\n\n".join(ancestor_blocks)
        + "\n\nCANDIDATE CUSTOM FOLLOW-UP PROMPT:\n"
        f"{request.candidate_prompt}\n\n"
        "Return strict RelationGateResponse JSON."
    )
    return system, user


def build_generate_node_prompts(request: GenerateNodeRequest) -> tuple[str, str]:
    """Build (system_instruction, user_prompt) for generating a node's prose, widget, and hooks."""
    tokens_csv = ", ".join(LUMINOUS_CSS_TOKENS)
    classes_csv = ", ".join(LUMINOUS_COMPONENT_CLASSES)
    topologies_txt = "\n".join(f"  - {desc}" for desc in _TOPOLOGY_GUIDANCE.values())

    system = (
        f"{SYSTEM_INSTRUCTION_CORE}\n\n"
        "TASK: Generate a complete Exploration Node payload containing:\n"
        "1. thematic_envelope (domain, core_phenomenon, key_constructs, seed_word)\n"
        "2. answer_markdown (canonical 5-movement analytical essay)\n"
        "3. extracted_anchors (>= 4 typed CausalAnchor objects with snake_case anchor_ids)\n"
        "4. candidate_followups (3 to 5 FollowUpSuggestion items across distinct operators)\n"
        "5. widget (self-contained Portable Luminous interactive SVG/HTML/JS payload)\n\n"
        "=== CONTRACT A: 5-MOVEMENT RHETORICAL BLUEPRINT (answer_markdown) ===\n"
        "Target ~850 to 1,400 words in a crisp journalistic-clinical register (zero fluff, "
        "zero raw '-->' or '--!>' sequences, zero broken citation artifacts like '`, `' or ',.'):\n"
        "- Movement 1 (Concrete Opening Vignette & Core Reframe): Present-tense 2nd-person scene "
        "('Picture...' / 'Watch...') with concrete micro-signals, refutation of a simplistic "
        "myth, and a thesis previewing the mechanism taxonomy.\n"
        "- Movement 2 (Categorized Mechanism Headings): Numbered or domain-paired ## / ### "
        "headings with memorable named metaphors, **bolded** domain constructs, empirical/"
        "theoretical anchors, and parallel causal contrasts.\n"
        "- Movement 3 (Conceptual Synthesis / Boundary Calibration): Whole-system synthesis, "
        "explicit moderators/caveats/counter-factors seeding future drill-down hooks, or a "
        "dense Markdown comparison table.\n"
        "- Movement 4 (Diagram Introduction Bridge): Preceded by a Markdown horizontal rule "
        "'---' on its own line; one concise imperative sentence naming the exact controls "
        "and variables manipulated in the diagram below.\n"
        "- Movement 5 (Guided Interaction Callout & Takeaway): Preceded by a second '---' on "
        "its own line (marking the preview widget sandwich slot); give a concrete experiment "
        "naming EXACT interactive widget button/chip/tab labels in **bold** followed by a "
        "'Notice...' diagnostic takeaway. EVERY bold UI control name in Movement 5 MUST appear "
        "verbatim in widget.control_labels and inside the widget DOM buttons/chips/tabs.\n\n"
        "=== CONTRACT B: SELF-CONTAINED PORTABLE LUMINOUS WIDGET (widget) ===\n"
        "The host runtime automatically supplies the 25 Luminous CSS custom properties and 12 "
        ".lumi-* classes, theme switching (light/dark/forced-colors), ResizeObserver, a11y "
        "live region, and window.pageVault. Your widget MUST obey ALL of these invariants:\n"
        f"- Available CSS tokens: {tokens_csv}\n"
        f"- Available .lumi-* classes: {classes_csv}\n"
        f"- Supported diagram topologies:\n{topologies_txt}\n"
        "- ZERO external JS or CSS links (<script src=...>, CDN URLs, @import are FORBIDDEN).\n"
        "- ZERO unsafe DOM APIs in widget_js: NEVER use .innerHTML, .outerHTML, "
        "insertAdjacentHTML, document.write, eval(, or new Function. Build/update DOM using "
        "only .textContent, document.createElement / createElementNS, and .replaceChildren().\n"
        "- TOKEN-ONLY SVG COLORATION: ZERO hardcoded #rgb or #rrggbb hex colors anywhere "
        "inside <svg>...</svg>! Use only var(--surface-container), var(--surface-dim), "
        "var(--accent-container), var(--primary), var(--error), var(--outline), "
        "var(--on-surface), var(--on-surface-variant), var(--on-surface-low), none, "
        "transparent, or currentColor.\n"
        "- STRUCTURE & A11Y: Root <div class='widget-container'> containing >= 2 interactive "
        "controls (<button>, role='tab', role='radio', or clickable SVG <g role='button' "
        "tabindex='0'>), an inline <svg viewBox='0 0 W H' role='img' aria-label='...'>, and "
        "an aria-live='polite' detail/synthesis region pre-populated on first paint.\n"
        "- MOTION: If widget_css defines @keyframes, it MUST also define "
        "@media (prefers-reduced-motion: reduce) disabling animations.\n"
        "- STATE PERSISTENCE: Maintain a minimal serializable state object and persist via "
        "window.pageVault under canonical key 'viz.state' (hydrating via window.pageVault.ready "
        "and window.pageVault.onRestore with allowlisted validation).\n\n"
        "=== CONTRACT C: FOLLOW-UP SUGGESTIONS (candidate_followups) ===\n"
        "Emit 3 to 5 high-specific-domain-value FollowUpSuggestion candidates spanning the 4 "
        "canonical operators (moderator_expansion, phenotype_bifurcation, mediator_micro_zoom, "
        "comparative_intervention). Every candidate MUST reference >= 1 anchor_id verbatim "
        "from your extracted_anchors list and avoid duplicating any visited prompt."
    )

    sections: list[str] = [f"CANONICAL PROMPT:\n{request.canonical_prompt}"]

    if request.thematic_envelope is not None:
        env = request.thematic_envelope
        sections.append(
            "ACTIVE THEMATIC ENVELOPE:\n"
            f"- Domain: {env.domain}\n"
            f"- Core phenomenon: {env.core_phenomenon}\n"
            f"- Key constructs: {', '.join(env.key_constructs)}\n"
            f"- Seed word: {env.seed_word or '(none)'}"
        )

    if request.ancestors:
        anc_lines = []
        for anc in request.ancestors:
            anchor_ids = ", ".join(a.anchor_id for a in anc.key_anchors)
            anc_lines.append(
                f"- Depth {anc.depth} ({anc.node_id}) {anc.title}: {anc.canonical_prompt} "
                f"[anchors: {anchor_ids}]"
            )
        sections.append("ANCESTOR LINEAGE:\n" + "\n".join(anc_lines))

    if request.bridge_statement:
        sections.append(
            "EXPLICIT CAUSAL BRIDGE (weave seamlessly into Movement 1 & framing):\n"
            f"{request.bridge_statement}"
        )

    if request.preferred_topology is not None:
        sections.append(
            f"PREFERRED DIAGRAM TOPOLOGY:\n{request.preferred_topology.value} — "
            f"{_TOPOLOGY_GUIDANCE[request.preferred_topology]}"
        )

    if request.visited_prompts:
        visited_txt = "\n".join(f"- {p}" for p in request.visited_prompts)
        sections.append(
            "ALREADY VISITED PROMPTS (do NOT repeat in candidate_followups):\n"
            f"{visited_txt}"
        )

    if request.offline_html:
        sections.append(
            "OFFLINE HTML MODE: Strict air-gapped CSP active; assume zero external fonts/CDNs."
        )

    if request.repair_feedback:
        issues_txt = "\n".join(
            f"- [{issue.check_id}] ({issue.severity}): {issue.message}"
            for issue in request.repair_feedback
        )
        sections.append(
            "REPAIR REQUIRED — PREVIOUS OUTPUT FAILED STATIC VALIDATION:\n"
            "Fix EVERY issue listed below while preserving full domain rigor:\n"
            f"{issues_txt}"
        )

    user = "\n\n".join(sections) + "\n\nReturn strict structured JSON."
    return system, user
