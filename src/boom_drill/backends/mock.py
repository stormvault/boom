"""Programmable MockBackend test double + shared portable_v1 widget synthesizer."""

from __future__ import annotations

import html
import re
from collections import deque

from boom_drill.backends.base import (
    BackendConfig,
    BackendHealth,
    BackendTimeoutError,
    BaseNeonBackend,
)
from boom_drill.corpus.parser import generate_node_id
from boom_drill.models.domain import (
    CausalAnchor,
    DiagramTopology,
    FollowUpOperator,
    FollowUpSuggestion,
    GeneratedWidgetPayload,
    GenerateNodeRequest,
    GenerateNodeResponse,
    RelationGateRequest,
    RelationGateResponse,
    SeedCandidate,
    SeedExpandRequest,
    SeedExpandResponse,
    ThematicEnvelope,
    TokenUsage,
)


def _slugify(text: str, *, max_len: int = 36) -> str:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return "_".join(tokens)[:max_len].strip("_") or "mechanism"


def synthesize_portable_widget(
    *,
    title: str,
    topology: DiagramTopology,
    control_labels: tuple[str, str, str] = (
        "Primary Driver",
        "Protective Buffer",
        "Baseline View",
    ),
    node_titles: tuple[str, str, str] = (
        "Upstream Trigger",
        "Core Mediator",
        "Observable Outcome",
    ),
    summary_text: str = "Toggle controls or select a diagram node to inspect the causal loop.",
) -> GeneratedWidgetPayload:
    """Build a minimal, 100%-validator-passing Portable Luminous (`portable_v1`) widget.

    Strictly obeys every ArtifactValidator rule:
      - Zero external JS/CSS
      - Zero unsafe DOM APIs (`.textContent` only)
      - Token-only SVG colors (zero `#rgb` / `#rrggbb` inside `<svg>`)
      - `.widget-container`, >= 3 interactive controls matching bold Movement-5 labels
      - `aria-live="polite"` panel pre-populated on first paint
      - `window.pageVault` persistence using `'viz.state'`
      - `@media (prefers-reduced-motion: reduce)` alongside `@keyframes`
    """
    viewbox = {
        DiagramTopology.WEIGHTED_CAUSAL_DAG: "0 0 680 468",
        DiagramTopology.SYSTEMIC_INTERACTION_TRIAD: "0 0 660 348",
        DiagramTopology.DUAL_BRANCH_BIFURCATION: "0 0 680 676",
        DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE: "0 0 680 480",
    }[topology]

    c1, c2, c3 = control_labels
    n1, n2, n3 = node_titles
    esc_title = html.escape(title)
    esc_c1, esc_c2, esc_c3 = html.escape(c1), html.escape(c2), html.escape(c3)
    esc_n1, esc_n2, esc_n3 = html.escape(n1), html.escape(n2), html.escape(n3)
    esc_summary = html.escape(summary_text)

    widget_css = """
.diagram-card {
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  border-radius: var(--r-container);
  padding: var(--spacing-l);
  display: flex;
  flex-direction: column;
  gap: var(--spacing-m);
}
.controls-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--spacing-s);
}
.diagram-svg {
  width: 100%;
  max-width: 680px;
  height: auto;
  display: block;
  margin: 0 auto;
}
.edge-active {
  stroke-dasharray: 6 6;
  animation: flowDash 1.4s linear infinite;
}
.node-group {
  cursor: pointer;
}
.node-group:focus-visible rect {
  stroke: var(--primary);
  stroke-width: 2.5;
}
.detail-panel {
  background: var(--surface-dim);
  border-radius: var(--r-l);
  padding: var(--spacing-l);
}
@keyframes flowDash {
  from { stroke-dashoffset: 24; }
  to { stroke-dashoffset: 0; }
}
@media (prefers-reduced-motion: reduce) {
  .edge-active {
    animation: none;
  }
}
""".strip()

    widget_html = f"""
<div class="widget-container" data-topology="{topology.value}">
  <div class="diagram-card">
    <h2 class="lumi-headline-s">{esc_title}</h2>
    <div class="controls-row" role="group" aria-label="Mechanism mode controls">
      <button type="button" class="lumi-btn lumi-btn--tonal"
              data-mode="driver" aria-pressed="true">{esc_c1}</button>
      <button type="button" class="lumi-btn lumi-btn--tonal"
              data-mode="buffer" aria-pressed="false">{esc_c2}</button>
      <button type="button" class="lumi-chip"
              data-mode="baseline" aria-pressed="false">{esc_c3}</button>
    </div>
    <svg class="diagram-svg" viewBox="{viewbox}" role="img" aria-label="{esc_title}">
      <defs>
        <marker id="lumi-caret" viewBox="0 0 10 10" refX="7.5" refY="5"
                markerUnits="userSpaceOnUse" markerWidth="10" markerHeight="10"
                orient="auto">
          <path d="M 3 1.2 L 7.5 5 L 3 8.8" fill="none" stroke="var(--primary)"
                stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
        </marker>
      </defs>
      <g class="edges-layer" pointer-events="none">
        <path id="edge-1-2" class="edge-active"
              d="M 196 154 C 223 154, 223 154, 250 154" fill="none"
              stroke="var(--primary)" stroke-width="2" marker-end="url(#lumi-caret)" />
        <path id="edge-2-3" class="edge-active"
              d="M 430 154 C 457 154, 457 154, 484 154" fill="none"
              stroke="var(--primary)" stroke-width="2" marker-end="url(#lumi-caret)" />
        <path id="edge-3-1" d="M 574 198 C 574 280, 106 280, 106 198" fill="none"
              stroke="var(--outline)" stroke-width="1.4" stroke-dasharray="0 4"
              stroke-linecap="round" />
      </g>
      <g class="nodes-layer">
        <g class="node-group" data-node="stage1" role="button"
           tabindex="0" aria-label="{esc_n1}">
          <rect x="16" y="114" width="180" height="80" rx="24"
                fill="var(--accent-container)" stroke="var(--primary)" stroke-width="1.6" />
          <text x="106" y="150" text-anchor="middle" fill="var(--on-surface)"
                font-family="var(--ff-sans)" font-size="14">{esc_n1}</text>
          <text x="106" y="172" text-anchor="middle" fill="var(--on-surface-variant)"
                font-family="var(--ff-mono)" font-size="12">stage 01</text>
        </g>
        <g class="node-group" data-node="stage2" role="button"
           tabindex="0" aria-label="{esc_n2}">
          <rect x="250" y="114" width="180" height="80" rx="24"
                fill="var(--surface-container)" stroke="var(--outline)" stroke-width="1.4" />
          <text x="340" y="150" text-anchor="middle" fill="var(--on-surface)"
                font-family="var(--ff-sans)" font-size="14">{esc_n2}</text>
          <text x="340" y="172" text-anchor="middle" fill="var(--on-surface-variant)"
                font-family="var(--ff-mono)" font-size="12">stage 02</text>
        </g>
        <g class="node-group" data-node="stage3" role="button"
           tabindex="0" aria-label="{esc_n3}">
          <rect x="484" y="114" width="180" height="80" rx="24"
                fill="var(--surface-container)" stroke="var(--outline)" stroke-width="1.4" />
          <text x="574" y="150" text-anchor="middle" fill="var(--on-surface)"
                font-family="var(--ff-sans)" font-size="14">{esc_n3}</text>
          <text x="574" y="172" text-anchor="middle" fill="var(--on-surface-variant)"
                font-family="var(--ff-mono)" font-size="12">stage 03</text>
        </g>
      </g>
    </svg>
    <section id="detailPanel" class="detail-panel" aria-live="polite">
      <h3 id="detailHeading" class="lumi-body-s-emphasized">{esc_n1} ({esc_c1})</h3>
      <p id="detailBody" class="lumi-body-s">{esc_summary}</p>
    </section>
  </div>
</div>
""".strip()

    widget_js = f"""
(() => {{
  const VALID_MODES = new Set(['driver', 'buffer', 'baseline']);
  const VALID_NODES = new Set(['stage1', 'stage2', 'stage3']);
  const MODE_LABELS = {{
    driver: {c1!r},
    buffer: {c2!r},
    baseline: {c3!r},
  }};
  const NODE_META = {{
    stage1: {{
      title: {n1!r},
      driver: 'Amplified activation along the primary causal driver feeds forward into stage 02.',
      buffer: 'Protective moderator dampens the initial trigger before escalation locks in.',
      baseline: 'Baseline sensitivity shows balanced coupling between trigger and mediator.',
    }},
    stage2: {{
      title: {n2!r},
      driver: 'Internal mediator translates upstream strain into rigid defensive regulation.',
      buffer: 'Grounded reality-testing keeps the mediator flexible and open to repair.',
      baseline: 'Core mediator routes incoming signals across adaptive and defensive paths.',
    }},
    stage3: {{
      title: {n3!r},
      driver: 'Downstream behavioral expression hardens into a self-reinforcing loop.',
      buffer: 'Buffered trajectory restores agency and interrupts compulsive escalation.',
      baseline: 'Observable pattern shifts proportionally to upstream driver vs buffer balance.',
    }},
  }};

  const state = {{ mode: 'driver', selectedNode: 'stage1' }};
  const modeButtons = Array.from(document.querySelectorAll('[data-mode]'));
  const nodeGroups = Array.from(document.querySelectorAll('[data-node]'));
  const headingEl = document.getElementById('detailHeading');
  const bodyEl = document.getElementById('detailBody');
  const edge12 = document.getElementById('edge-1-2');
  const edge23 = document.getElementById('edge-2-3');

  function syncControlsFromState() {{
    modeButtons.forEach((btn) => {{
      const active = btn.dataset.mode === state.mode;
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    }});
    nodeGroups.forEach((group) => {{
      const rect = group.querySelector('rect');
      if (!rect) return;
      const isSelected = group.dataset.node === state.selectedNode;
      const fillToken = isSelected ? 'var(--accent-container)' : 'var(--surface-container)';
      rect.setAttribute('fill', fillToken);
      rect.setAttribute('stroke', isSelected ? 'var(--primary)' : 'var(--outline)');
    }});
  }}

  function updateViz() {{
    const meta = NODE_META[state.selectedNode] || NODE_META.stage1;
    const modeLabel = MODE_LABELS[state.mode] || MODE_LABELS.driver;
    if (headingEl) headingEl.textContent = meta.title + ' (' + modeLabel + ')';
    if (bodyEl) bodyEl.textContent = meta[state.mode] || meta.driver;
    const strokeToken = state.mode === 'buffer' ? 'var(--chart-3)' : 'var(--primary)';
    if (edge12) edge12.setAttribute('stroke', strokeToken);
    if (edge23) edge23.setAttribute('stroke', strokeToken);
  }}

  function saveUserState() {{
    if (window.pageVault && typeof window.pageVault.save === 'function') {{
      try {{
        window.pageVault.save('viz.state', {{
          mode: state.mode,
          selectedNode: state.selectedNode,
        }});
      }} catch (_err) {{
        // Ignore storage quota or untrusted-event gate errors.
      }}
    }}
  }}

  function applySavedState(raw) {{
    if (!raw || typeof raw !== 'object') return;
    if (typeof raw.mode === 'string' && VALID_MODES.has(raw.mode)) {{
      state.mode = raw.mode;
    }}
    if (typeof raw.selectedNode === 'string' && VALID_NODES.has(raw.selectedNode)) {{
      state.selectedNode = raw.selectedNode;
    }}
    syncControlsFromState();
    updateViz();
  }}

  modeButtons.forEach((btn) => {{
    btn.addEventListener('click', () => {{
      const next = btn.dataset.mode;
      if (!next || !VALID_MODES.has(next)) return;
      state.mode = next;
      syncControlsFromState();
      updateViz();
      saveUserState();
    }});
  }});

  nodeGroups.forEach((group) => {{
    const activate = () => {{
      const next = group.dataset.node;
      if (!next || !VALID_NODES.has(next)) return;
      state.selectedNode = next;
      syncControlsFromState();
      updateViz();
      saveUserState();
    }};
    group.addEventListener('click', activate);
    group.addEventListener('keydown', (evt) => {{
      if (evt.key === 'Enter' || evt.key === ' ') {{
        evt.preventDefault();
        activate();
      }}
    }});
  }});

  async function hydrateState() {{
    if (!window.pageVault) return;
    try {{
      if (window.pageVault.ready) await window.pageVault.ready;
      const saved = await window.pageVault.load('viz.state');
      if (saved) applySavedState(saved);
      if (typeof window.pageVault.onRestore === 'function') {{
        window.pageVault.onRestore((snapshot) => {{
          if (snapshot && snapshot['viz.state']) applySavedState(snapshot['viz.state']);
        }});
      }}
    }} catch (_err) {{
      // Keep default pre-populated first paint.
    }}
  }}

  syncControlsFromState();
  updateViz();
  hydrateState();
}})();
""".strip()

    return GeneratedWidgetPayload(
        title=title,
        topology=topology,
        viewbox=viewbox,
        widget_css=widget_css,
        widget_html=widget_html,
        widget_js=widget_js,
        control_labels=[c1, c2, c3],
    )


def synthesize_five_movement_answer(
    *,
    prompt: str,
    bridge_statement: str | None = None,
    control_labels: tuple[str, str, str] = (
        "Primary Driver",
        "Protective Buffer",
        "Baseline View",
    ),
    mechanism_headings: tuple[str, str] = (
        "Core Causal Coupling (The Amplification Loop)",
        "Protective Counter-Forces (The Stabilization Lever)",
    ),
) -> str:
    """Synthesize a crisp 5-movement Markdown essay with bold Movement-5 UI label alignment."""
    c1, c2, c3 = control_labels
    h1, h2 = mechanism_headings
    bridge_para = f"\n\n{bridge_statement.strip()}" if bridge_statement else ""
    return (
        f"Picture watching a system respond under pressure to the exact tension raised in "
        f"this inquiry: {prompt.strip()} Before any single symptom surfaces, interacting "
        f"variables are already renegotiating balance beneath the frame. Contrary to single-cause "
        f"shorthand, durable behavioral and systemic outcomes emerge from coupled feedback "
        f"pathways rather than isolated traits.{bridge_para}\n\n"
        f"## 1. {h1}\n\n"
        f"When the **primary driver** intensifies without counter-pressure, upstream inputs "
        f"funnel directly through the **core mediator**. Each cycle narrows adaptive bandwidth "
        f"and hardens the observable pattern, turning a situational coping response into an "
        f"automatic defensive routine.\n\n"
        f"## 2. {h2}\n\n"
        f"Introducing a **protective buffer** alters the gain of the entire circuit. Rather than "
        f"erasing upstream vulnerability overnight, the buffer breaks the closed echo chamber "
        f"and restores agency at the mediator stage before rigid outcomes lock in.\n\n"
        f"## Boundary Conditions and Causal Scope\n\n"
        f"System trajectories remain sensitive to developmental timing, contextual arenas, and "
        f"targeted repair levers. Shifting any boundary moderator changes how tightly the "
        f"feedback loop remains coiled.\n\n"
        f"---\n\n"
        f"Use the interactive diagram below to toggle between **{c1}**, **{c2}**, and "
        f"**{c3}** while selecting each stage to trace how gain shifts across the circuit.\n\n"
        f"---\n\n"
        f"Try switching from **{c1}** to **{c2}**, then click back to **{c3}**. Notice how "
        f"introducing a single calibrated moderator immediately changes the mediator dynamics "
        f"and interrupts downstream escalation without requiring a total reset."
    )


class MockBackend(BaseNeonBackend):
    """Programmable in-memory NeonBackend test double with fault injection."""

    def __init__(
        self,
        config: BackendConfig | None = None,
        *,
        seed_responses: list[SeedExpandResponse] | None = None,
        relation_responses: list[RelationGateResponse] | None = None,
        node_responses: list[GenerateNodeResponse] | None = None,
        inject_invalid_html_once: bool = False,
        inject_invalid_html_always: bool = False,
        inject_timeout: bool = False,
        inject_error: Exception | None = None,
        deterministic_ids: bool = True,
    ) -> None:
        self.config = config or BackendConfig(backend="mock")
        self._seed_queue: deque[SeedExpandResponse] = deque(seed_responses or [])
        self._relation_queue: deque[RelationGateResponse] = deque(relation_responses or [])
        self._node_queue: deque[GenerateNodeResponse] = deque(node_responses or [])
        self.inject_invalid_html_once = inject_invalid_html_once
        self.inject_invalid_html_always = inject_invalid_html_always
        self.inject_timeout = inject_timeout
        self.inject_error = inject_error
        self.deterministic_ids = deterministic_ids

        self._invalid_injected_count = 0
        self.seed_calls: list[SeedExpandRequest] = []
        self.relation_calls: list[RelationGateRequest] = []
        self.generate_calls: list[GenerateNodeRequest] = []

    @property
    def name(self) -> str:
        return "mock"

    async def check_health(self) -> BackendHealth:
        return BackendHealth(
            backend=self.name,
            available=True,
            model=self.config.model or "mock-gemini-4-neon-xhigh",
            thinking_level=self.config.thinking_level,
            auth_status="mock_ready",
            version="mock-1.0",
        )

    async def expand_seed(self, request: SeedExpandRequest) -> SeedExpandResponse:
        self.seed_calls.append(request)
        self._maybe_raise_fault()
        if self._seed_queue:
            return self._seed_queue.popleft()

        word = request.seed_word.strip()
        domain = request.domain_hint or f"Systems Analysis of {word.title()}"
        return SeedExpandResponse(
            seed_word=word,
            candidates=[
                SeedCandidate(
                    rank=1,
                    domain=domain,
                    angle_title=f"Upstream Causal Pathways Driving {word.title()}",
                    canonical_prompt=(
                        f"How do upstream relational and structural drivers combine to produce "
                        f"distinct {word} outcomes across developmental stages?"
                    ),
                    interacting_variables=[
                        "Primary Driver",
                        "Core Mediator",
                        "Protective Buffer",
                        "Observable Outcome",
                    ],
                    recommended_topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
                    rationale=(
                        f"Maps multi-factor etiology of {word} into a weighted causal DAG."
                    ),
                ),
                SeedCandidate(
                    rank=2,
                    domain=domain,
                    angle_title=f"Systemic Moderator Triad in {word.title()}",
                    canonical_prompt=(
                        f"How do opposing environmental moderators interact with baseline "
                        f"vulnerability to amplify or buffer {word} dynamics?"
                    ),
                    interacting_variables=[
                        "Amplifying Moderator",
                        "Protective Moderator",
                        "Baseline Sensitivity",
                    ],
                    recommended_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                    rationale="Captures 2-axis moderator interaction inside a systemic triad.",
                ),
                SeedCandidate(
                    rank=3,
                    domain=domain,
                    angle_title=f"Dual-Arena Behavioral Bifurcation of {word.title()}",
                    canonical_prompt=(
                        f"How do overt and covert manifestations of {word} diverge under "
                        f"acute stress across interpersonal and institutional arenas?"
                    ),
                    interacting_variables=[
                        "Acute Trigger",
                        "Overt Branch",
                        "Covert Branch",
                        "Arena Context",
                    ],
                    recommended_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                    rationale="Compares parallel phenotypic trajectories under a shared threat.",
                ),
            ],
            usage=TokenUsage(
                backend=self.name,
                model="mock-gemini-4-neon-xhigh",
                thinking_level=self.config.thinking_level,
                input_tokens=120,
                output_tokens=240,
                thinking_tokens=64,
                duration_seconds=0.01,
            ),
        )

    async def evaluate_relation(
        self, request: RelationGateRequest
    ) -> RelationGateResponse:
        self.relation_calls.append(request)
        self._maybe_raise_fault()
        if self._relation_queue:
            return self._relation_queue.popleft()

        first_anchor = (
            request.ancestors[-1].key_anchors[0].anchor_id
            if request.ancestors and request.ancestors[-1].key_anchors
            else "core_mediator"
        )
        return RelationGateResponse(
            causal_continuity=0.88,
            mechanistic_framing=0.86,
            domain_integrity=0.92,
            scope_discipline=0.84,
            operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
            matched_anchor_ids=[first_anchor],
            bridge_statement=(
                f"Directly extends ancestor anchor '{first_anchor}' to examine "
                f"sub-mechanism dynamics."
            ),
            diagnosis="Strong mechanistic continuation anchored to the parent chain.",
            reformulation_suggestions=[
                f"Zoom into how {first_anchor} shifts under acute trigger load.",
                f"Compare how {first_anchor} diverges across two real-world arenas.",
            ],
            usage=TokenUsage(
                backend=self.name,
                model="mock-gemini-4-neon-xhigh",
                thinking_level=self.config.thinking_level,
                input_tokens=180,
                output_tokens=110,
                thinking_tokens=48,
                duration_seconds=0.01,
            ),
        )

    async def generate_node(
        self, request: GenerateNodeRequest
    ) -> GenerateNodeResponse:
        self.generate_calls.append(request)
        self._maybe_raise_fault()
        if self._node_queue:
            return self._node_queue.popleft()

        topology = request.preferred_topology or DiagramTopology.WEIGHTED_CAUSAL_DAG
        slug = _slugify(request.canonical_prompt, max_len=24)
        envelope = request.thematic_envelope or ThematicEnvelope(
            domain="Systems Dynamics",
            core_phenomenon=request.canonical_prompt[:80],
            key_constructs=["primary_driver", "core_mediator", "protective_buffer"],
        )

        anchors = [
            CausalAnchor(
                anchor_id=f"{slug}_driver",
                label="Primary Driver",
                kind="pathway",
                summary="Upstream causal pressure initiating the modeled mechanism.",
            ),
            CausalAnchor(
                anchor_id=f"{slug}_mediator",
                label="Core Mediator",
                kind="mediator",
                summary="Internal regulation circuit routing upstream signals.",
            ),
            CausalAnchor(
                anchor_id=f"{slug}_buffer",
                label="Protective Buffer",
                kind="moderator",
                summary="Counter-force moderating loop amplification.",
            ),
            CausalAnchor(
                anchor_id=f"{slug}_outcome",
                label="Observable Outcome",
                kind="outcome",
                summary="Downstream behavioral phenotype resulting from the loop.",
            ),
        ]

        controls = ("Primary Driver", "Protective Buffer", "Baseline View")
        widget = synthesize_portable_widget(
            title=f"Interactive Dynamics: {request.canonical_prompt[:48]}",
            topology=topology,
            control_labels=controls,
        )

        should_corrupt = self.inject_invalid_html_always or (
            self.inject_invalid_html_once and self._invalid_injected_count == 0
        )
        if should_corrupt:
            self._invalid_injected_count += 1
            widget = widget.model_copy(
                update={
                    "widget_html": widget.widget_html.replace(
                        'stroke="var(--primary)"', 'stroke="#ff0000"'
                    ),
                    "widget_js": widget.widget_js + "\ndocument.body.innerHTML = 'bad';\n",
                }
            )

        answer = synthesize_five_movement_answer(
            prompt=request.canonical_prompt,
            bridge_statement=request.bridge_statement,
            control_labels=controls,
        )

        followups = [
            FollowUpSuggestion(
                suggestion_id=f"{slug}_mod",
                title="Moderator Axis Expansion",
                prompt=(
                    f"How does an unmodeled external moderator interact with {anchors[0].label} "
                    f"to reshape {anchors[3].label}?"
                ),
                operator=FollowUpOperator.MODERATOR_EXPANSION,
                anchor_ids=[anchors[0].anchor_id, anchors[2].anchor_id],
                target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                rationale="Promotes the protective moderator into an explicit second axis.",
                specific_domain_value=0.90,
                causal_anchor_strength=0.92,
                diagram_suitability=0.90,
            ),
            FollowUpSuggestion(
                suggestion_id=f"{slug}_bif",
                title="Dual-Arena Phenotype Bifurcation",
                prompt=(
                    f"How does {anchors[3].label} bifurcate into overt versus covert responses "
                    f"across distinct real-world arenas?"
                ),
                operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
                anchor_ids=[anchors[3].anchor_id],
                target_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                rationale="Splits terminal phenotypes across contrasting arenas.",
                specific_domain_value=0.87,
                causal_anchor_strength=0.88,
                diagram_suitability=0.92,
            ),
            FollowUpSuggestion(
                suggestion_id=f"{slug}_med",
                title="Mediator Feedback Micro-Zoom",
                prompt=(
                    f"What internal feedback loop drives acute state oscillation inside "
                    f"{anchors[1].label} when {anchors[2].label} fails?"
                ),
                operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                anchor_ids=[anchors[1].anchor_id, anchors[2].anchor_id],
                target_topology=DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE,
                rationale="Zooms into the internal mediator transition loop.",
                specific_domain_value=0.85,
                causal_anchor_strength=0.90,
                diagram_suitability=0.88,
            ),
        ]

        seed_str = f"mock:{request.canonical_prompt}:{len(self.generate_calls)}"
        fixed_id = (
            generate_node_id(deterministic_seed=seed_str)
            if self.deterministic_ids
            else None
        )

        return GenerateNodeResponse(
            thematic_envelope=envelope,
            answer_markdown=answer,
            extracted_anchors=anchors,
            candidate_followups=followups,
            widget=widget,
            fixed_node_id=fixed_id,
            usage=TokenUsage(
                backend=self.name,
                model="mock-gemini-4-neon-xhigh",
                thinking_level=self.config.thinking_level,
                input_tokens=420,
                output_tokens=980,
                thinking_tokens=310,
                duration_seconds=0.02,
            ),
        )

    def _maybe_raise_fault(self) -> None:
        if self.inject_timeout:
            raise BackendTimeoutError("MockBackend injected timeout.")
        if self.inject_error is not None:
            raise self.inject_error
