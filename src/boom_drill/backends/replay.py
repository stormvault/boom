"""Deterministic offline ReplayBackend over real `/home/self/git/boom/psychology/` HTML files."""

from __future__ import annotations

import re
from pathlib import Path

from boom_drill.backends.base import (
    BackendConfig,
    BackendHealth,
    BackendUnavailableError,
    BaseNeonBackend,
)
from boom_drill.backends.mock import (
    synthesize_five_movement_answer,
    synthesize_portable_widget,
)
from boom_drill.corpus.parser import generate_node_id, parse_artifact_file
from boom_drill.models.domain import (
    CausalAnchor,
    DiagramTopology,
    FollowUpOperator,
    FollowUpSuggestion,
    GenerateNodeRequest,
    GenerateNodeResponse,
    ParsedArtifact,
    RelationGateRequest,
    RelationGateResponse,
    SeedCandidate,
    SeedExpandRequest,
    SeedExpandResponse,
    ThematicEnvelope,
    TokenUsage,
)

ROOT_CORPUS_ID = "aaf30a58e9e55b7c"
FATHER_TRIAD_ID = "c6a462a14546fbbd"
BIFURCATION_ID = "357e7709832db0ea"

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _token_jaccard(text_a: str, text_b: str) -> float:
    ta = _tokenize(text_a)
    tb = _tokenize(text_b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


PSYCHOLOGY_ENVELOPE = ThematicEnvelope(
    domain="Developmental & Clinical Psychology",
    core_phenomenon="Developmental etiology and adult expression of narcissism in men",
    key_constructs=[
        "maternal overvaluation",
        "emotional coldness & conditional regard",
        "overprotection",
        "enmeshment",
        "intermittent idealization/devaluation",
        "false self",
        "paternal care buffer",
        "grandiose vs. vulnerable narcissism",
    ],
    seed_word="narcissism",
)


def resolve_default_corpus_dir(explicit: Path | None = None) -> Path:
    """Locate the read-only `psychology/` corpus directory without hardcoding HTML."""
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit.expanduser())
    candidates.extend(
        [
            Path.cwd() / "psychology",
            Path(__file__).resolve().parents[3] / "psychology",
            Path("/home/self/git/boom/psychology"),
        ]
    )
    for cand in candidates:
        if cand.is_dir() and any(cand.glob("interactive_visual_im_*.html")):
            return cand
    return explicit if explicit is not None else Path("/home/self/git/boom/psychology")


def psychology_anchors_for_node(node_id: str) -> list[CausalAnchor]:
    """Return exact corpus-grounded CausalAnchors harvested from the 3 psychology files."""
    if node_id == ROOT_CORPUS_ID:
        return [
            CausalAnchor(
                anchor_id="maternal_overvaluation",
                label="Maternal Overvaluation (Pedestal Trap)",
                kind="pathway",
                summary=(
                    "Reality-detached praise fostering entitlement and fear of ordinary failure."
                ),
            ),
            CausalAnchor(
                anchor_id="coldness_conditional_regard",
                label="Emotional Coldness & Conditional Regard",
                kind="pathway",
                summary="Affection behind a performance paywall driving psychological control.",
            ),
            CausalAnchor(
                anchor_id="maternal_overprotection",
                label="Maternal Overprotection & Micromanaged Autonomy",
                kind="pathway",
                summary="Hovering and rescuing that hollows out earned self-efficacy.",
            ),
            CausalAnchor(
                anchor_id="maternal_enmeshment",
                label="Maternal Enmeshment & Surrogate Partnering",
                kind="pathway",
                summary="Covert role reversal drafting the son as emotional regulator.",
            ),
            CausalAnchor(
                anchor_id="intermittent_idealization_devaluation",
                label="Alternating Idealization and Devaluation",
                kind="pathway",
                summary="Intermittent-reward home wiring hypervigilant approval-seeking.",
            ),
            CausalAnchor(
                anchor_id="false_self",
                label="False Self Construction",
                kind="mediator",
                summary="Winnicott/Kohut bulletproof persona hiding an unmirrored interior.",
            ),
            CausalAnchor(
                anchor_id="hollowed_competence",
                label="Hollowed Competence & External Dependence",
                kind="mediator",
                summary="Fragile agency paired with expectation that others clear obstacles.",
            ),
            CausalAnchor(
                anchor_id="grandiose_vs_vulnerable",
                label="Grandiose vs. Vulnerable Adult Masks",
                kind="outcome",
                summary=(
                    "Terminal split between overt status-chasing bravado and covert "
                    "hyper-defensiveness."
                ),
            ),
            CausalAnchor(
                anchor_id="paternal_care_buffer",
                label="Paternal Care Protective Buffer",
                kind="moderator",
                summary="Engaged fathering buffering maternal overvaluation and distress.",
            ),
            CausalAnchor(
                anchor_id="absent_passive_father",
                label="Absent or Passive Father Vacuum",
                kind="caveat",
                summary="Emotional paternal absence creating the vacuum for maternal enmeshment.",
            ),
            CausalAnchor(
                anchor_id="gender_socialization_caveat",
                label="Gender Socialization Divergence (Sons vs. Daughters)",
                kind="caveat",
                summary=(
                    "Cultural masculinity scripts rewarding overt dominance in sons vs "
                    "inward shame in daughters."
                ),
            ),
            CausalAnchor(
                anchor_id="romantic_workplace_arenas",
                label="Romantic Dating & Workplace Reinforcement Arenas",
                kind="arena",
                summary=(
                    "Adult relational and organizational arenas where narcissistic armor hardens."
                ),
            ),
        ]

    if node_id == FATHER_TRIAD_ID:
        return [
            CausalAnchor(
                anchor_id="protective_third_father",
                label="Engaged Grounded Father (Protective Third)",
                kind="moderator",
                summary="Steady father breaking mother-son fusion and defusing pedestals.",
            ),
            CausalAnchor(
                anchor_id="absent_passive_father_vacuum",
                label="Absent or Passive Father Vacuum",
                kind="pathway",
                summary=(
                    "Empty paternal chair accelerating maternal enmeshment and boundary collapse."
                ),
            ),
            CausalAnchor(
                anchor_id="father_hunger",
                label="Father-Hunger Overcompensation",
                kind="mediator",
                summary=(
                    "Herzog's unarticulated paternal ache splitting into bravado or resentment."
                ),
            ),
            CausalAnchor(
                anchor_id="narcissistic_father_trophy",
                label="Narcissistic Father Trophy Projection",
                kind="pathway",
                summary="Paternal overvaluation treating the son as a prestige brand extension.",
            ),
            CausalAnchor(
                anchor_id="adolescent_ambush",
                label="The Adolescent Ambush",
                kind="mechanism",
                summary=(
                    "Low paternal warmth in infancy flipping to controlling overinvolvement "
                    "in adolescence."
                ),
            ),
            CausalAnchor(
                anchor_id="avoidant_attachment",
                label="Avoidant Emotional Wiring",
                kind="outcome",
                summary="Shutting down vulnerability under paternal mockery or dismissal.",
            ),
            CausalAnchor(
                anchor_id="pedestal_and_hammer",
                label="The Pedestal & The Hammer",
                kind="pathway",
                summary=(
                    "Enmeshing/overvaluing mother colliding with critical/grandiose rival father."
                ),
            ),
            CausalAnchor(
                anchor_id="dual_narcissism_disorganized",
                label="Dual Narcissism & Disorganized Attachment",
                kind="outcome",
                summary=(
                    "No safe harbor yielding erratic oscillation between clinging and withdrawal."
                ),
            ),
            CausalAnchor(
                anchor_id="intergenerational_parenting",
                label="Intergenerational Fatherhood Transmission",
                kind="caveat",
                summary=(
                    "Adult sons of enmeshing mothers and passive/narcissistic fathers "
                    "parenting their own children."
                ),
            ),
        ]

    if node_id == BIFURCATION_ID:
        return [
            CausalAnchor(
                anchor_id="antagonistic_core",
                label="Shared Antagonistic Core",
                kind="mechanism",
                summary="Common entitlement, self-absorption, and low empathy under ego threat.",
            ),
            CausalAnchor(
                anchor_id="shared_ego_threat",
                label="Shared Ego Threat Hub",
                kind="mediator",
                summary="Identical perceived status loss or boundary triggering divergent armor.",
            ),
            CausalAnchor(
                anchor_id="grandiose_vulnerable_oscillation",
                label="Grandiose-Vulnerable State Oscillation",
                kind="mechanism",
                summary=(
                    "Rapid collapse from grandiose bravado into vulnerable martyrdom under "
                    "acute status loss."
                ),
            ),
            CausalAnchor(
                anchor_id="romantic_control_loops",
                label="Romantic Relationship Control Traps",
                kind="arena",
                summary="Overt territorial dominance versus covert guilt scorecards and collapse.",
            ),
            CausalAnchor(
                anchor_id="workplace_feedback_loops",
                label="Workplace Positioning & Feedback Loops",
                kind="arena",
                summary=(
                    "Short-burst spectacle and blame-shifting versus passive stalling and "
                    "martyr overtime."
                ),
            ),
            CausalAnchor(
                anchor_id="overt_counterattack",
                label="Overt Counterattack Defense",
                kind="outcome",
                summary=(
                    "Tone-policing, volume spike, and instant timeline rewriting when held "
                    "accountable."
                ),
            ),
            CausalAnchor(
                anchor_id="covert_guilt_collapse",
                label="Covert Wounded Collapse Defense",
                kind="outcome",
                summary=(
                    "Self-pity collapse forcing partners and managers to abandon grievances "
                    "and soothe him."
                ),
            ),
        ]

    return []


class ReplayBackend(BaseNeonBackend):
    """Deterministic offline driver replaying real `/home/self/git/boom/psychology/` files."""

    def __init__(self, config: BackendConfig | None = None) -> None:
        self.config = config or BackendConfig(backend="replay")
        self.corpus_dir = resolve_default_corpus_dir(self.config.corpus_dir)
        self._artifacts: dict[str, ParsedArtifact] = {}
        self._raw_html: dict[str, str] = {}
        self._loaded = False

    @property
    def name(self) -> str:
        return "replay"

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if not self.corpus_dir.is_dir():
            raise BackendUnavailableError(
                f"Replay corpus directory not found: {self.corpus_dir}"
            )
        files = sorted(self.corpus_dir.glob("interactive_visual_im_*.html"))
        if not files:
            raise BackendUnavailableError(
                f"No interactive_visual_im_*.html corpus files found in {self.corpus_dir}"
            )
        for path in files:
            raw = path.read_text(encoding="utf-8")
            parsed = parse_artifact_file(path)
            self._artifacts[parsed.node_id] = parsed
            self._raw_html[parsed.node_id] = raw
        self._loaded = True

    async def check_health(self) -> BackendHealth:
        try:
            self._ensure_loaded()
        except BackendUnavailableError as exc:
            return BackendHealth(
                backend=self.name,
                available=False,
                model="replay-corpus-v1",
                thinking_level=self.config.thinking_level,
                auth_status="corpus_missing",
                error=str(exc),
            )
        return BackendHealth(
            backend=self.name,
            available=True,
            model="replay-corpus-v1",
            thinking_level=self.config.thinking_level,
            auth_status="offline_ready",
            version="1.0",
            details={
                "corpus_dir": str(self.corpus_dir),
                "loaded_node_ids": sorted(self._artifacts),
            },
        )

    async def expand_seed(self, request: SeedExpandRequest) -> SeedExpandResponse:
        self._ensure_loaded()
        seed = request.seed_word.strip()
        if seed.lower() == "narcissism" and ROOT_CORPUS_ID in self._artifacts:
            root_prompt = self._artifacts[ROOT_CORPUS_ID].prompt
            father_prompt = (
                self._artifacts[FATHER_TRIAD_ID].prompt
                if FATHER_TRIAD_ID in self._artifacts
                else (
                    "How does a father's presence, absence, passivity, or own narcissism "
                    "interact with maternal parenting styles in shaping narcissism in sons?"
                )
            )
            bif_prompt = (
                self._artifacts[BIFURCATION_ID].prompt
                if BIFURCATION_ID in self._artifacts
                else (
                    "Compare how grandiose narcissism and vulnerable (covert) narcissism "
                    "show up differently in men's romantic and workplace relationships."
                )
            )
            candidates = [
                SeedCandidate(
                    rank=1,
                    domain="Developmental & Clinical Psychology",
                    angle_title="Maternal Relational Pathways to Adult Male Narcissism",
                    canonical_prompt=root_prompt,
                    interacting_variables=[
                        "Maternal Overvaluation",
                        "Emotional Coldness & Conditional Regard",
                        "Overprotection",
                        "Enmeshment",
                        "Intermittent Idealization/Devaluation",
                        "Masculinity Socialization",
                    ],
                    recommended_topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
                    rationale=(
                        "Traces five empirically grounded maternal pathways through childhood "
                        "adaptations into adult grandiose, vulnerable, and ambivalent patterns."
                    ),
                ),
                SeedCandidate(
                    rank=2,
                    domain="Developmental & Clinical Psychology",
                    angle_title="Mother x Father Family-Triad Interaction Dynamics",
                    canonical_prompt=father_prompt,
                    interacting_variables=[
                        "Mother Relational Style",
                        "Father Stance",
                        "Protective Third Buffer",
                        "Enmeshment Vacuum",
                        "Disorganized Attachment",
                    ],
                    recommended_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                    rationale=(
                        "Models how paternal care buffers or compounds maternal dynamics inside "
                        "a 4x4 family triangle."
                    ),
                ),
                SeedCandidate(
                    rank=3,
                    domain="Personality & Interpersonal Psychology",
                    angle_title="Grandiose vs. Vulnerable Bifurcation Under Ego Threat",
                    canonical_prompt=bif_prompt,
                    interacting_variables=[
                        "Shared Ego Threat",
                        "Romantic Arena",
                        "Workplace Arena",
                        "Grandiose Counterattack",
                        "Vulnerable Collapse",
                    ],
                    recommended_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                    rationale=(
                        "Contrasts overt and covert defensive trajectories triggered by the "
                        "exact same ego injury across adult arenas."
                    ),
                ),
            ]
        else:
            domain = request.domain_hint or f"Applied Systems Analysis ({seed.title()})"
            candidates = [
                SeedCandidate(
                    rank=1,
                    domain=domain,
                    angle_title=f"Multi-Factor Etiology of {seed.title()}",
                    canonical_prompt=(
                        f"How do interacting upstream drivers route through core mediators to "
                        f"produce distinct adult or systemic patterns of {seed}?"
                    ),
                    interacting_variables=[
                        "Primary Driver",
                        "Core Mediator",
                        "Protective Buffer",
                        "Observable Outcome",
                    ],
                    recommended_topology=DiagramTopology.WEIGHTED_CAUSAL_DAG,
                    rationale=(
                        "Builds a 3-stage weighted causal DAG from upstream drivers to outcomes."
                    ),
                ),
                SeedCandidate(
                    rank=2,
                    domain=domain,
                    angle_title=f"Moderator Triad Shaping {seed.title()}",
                    canonical_prompt=(
                        f"How do amplifying stressors and protective buffers interact inside a "
                        f"systemic triad to redirect {seed} trajectories?"
                    ),
                    interacting_variables=[
                        "Amplifier Axis",
                        "Buffer Axis",
                        "Focal System",
                    ],
                    recommended_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                    rationale="Contrasts two orthogonal moderators across a 3-node triad.",
                ),
                SeedCandidate(
                    rank=3,
                    domain=domain,
                    angle_title=f"Overt vs. Covert Bifurcation of {seed.title()}",
                    canonical_prompt=(
                        f"How does {seed} bifurcate into contrasting behavioral trajectories "
                        f"under acute stress across distinct real-world arenas?"
                    ),
                    interacting_variables=[
                        "Acute Trigger",
                        "Focal Threat Hub",
                        "Overt Branch",
                        "Covert Branch",
                    ],
                    recommended_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                    rationale="Maps parallel responses triggered by a shared focal disruption.",
                ),
            ]

        return SeedExpandResponse(
            seed_word=seed,
            candidates=candidates,
            usage=TokenUsage(
                backend=self.name,
                model="replay-corpus-v1",
                thinking_level=self.config.thinking_level,
                duration_seconds=0.001,
            ),
        )

    async def evaluate_relation(
        self, request: RelationGateRequest
    ) -> RelationGateResponse:
        """Deterministic local 4-factor Relation Gate matching all 8 rows of the matrix."""
        self._ensure_loaded()
        prompt = request.candidate_prompt.strip()
        lower = prompt.lower()
        prompt_tokens = _tokenize(prompt)

        ancestor_anchors: dict[str, CausalAnchor] = {}
        for anc in request.ancestors:
            for anchor in anc.key_anchors:
                ancestor_anchors.setdefault(anchor.anchor_id, anchor)

        all_anchor_ids = list(ancestor_anchors)

        def pick_anchors(*preferred: str) -> list[str]:
            found = [aid for aid in preferred if aid in ancestor_anchors]
            if found:
                return found
            return all_anchor_ids[:2]

        # 1. Explicit Scope Explosion detection
        scope_explosion_cues = (
            "entire history",
            "every dsm",
            "all dsm",
            "all personality disorders",
            "every personality disorder",
            "summarize the entire",
            "encyclopedic",
            "complete history of psychology",
        )
        if any(cue in lower for cue in scope_explosion_cues):
            return RelationGateResponse(
                causal_continuity=0.52,
                mechanistic_framing=0.50,
                domain_integrity=0.72,
                scope_discipline=0.14,
                operator=None,
                matched_anchor_ids=pick_anchors("grandiose_vs_vulnerable", "false_self"),
                diagnosis=(
                    "Scope explosion: requests an encyclopedic survey of clinical psychology "
                    "and every DSM-5 personality disorder, abandoning thread dynamics."
                ),
                reformulation_suggestions=[
                    (
                        "How does grandiose-versus-vulnerable narcissism diverge from borderline "
                        "rejection sensitivity under maternal conditional regard?"
                    ),
                    (
                        "Which developmental pathways distinguish covert narcissistic defenses "
                        "from avoidant attachment in adult men?"
                    ),
                ],
                usage=self._replay_usage(),
            )

        # 2. Explicit Non-Mechanistic / Biographical Trivia detection
        trivia_cues = (
            "famous",
            "celebrities",
            "celebrity",
            "historical figures",
            "top 10",
            "list 10",
            "list ten",
            "who were narcissists",
            "fun facts",
        )
        if any(cue in lower for cue in trivia_cues) or bool(
            re.search(r"\blist\s+\d+\b", lower)
        ):
            return RelationGateResponse(
                causal_continuity=0.50,
                mechanistic_framing=0.18,
                domain_integrity=0.66,
                scope_discipline=0.58,
                operator=None,
                matched_anchor_ids=pick_anchors("grandiose_vs_vulnerable", "false_self"),
                diagnosis=(
                    "Non-mechanistic biographical trivia: asks for a static list of famous "
                    "individuals rather than interacting causal variables or state dynamics."
                ),
                reformulation_suggestions=[
                    (
                        "How do grandiose and vulnerable narcissistic defenses manifest under "
                        "public scrutiny and status loss?"
                    ),
                    (
                        "How does maternal overvaluation combined with emotional coldness "
                        "engineer a brittle false self?"
                    ),
                ],
                usage=self._replay_usage(),
            )

        # 3. Surface Lexical Drift (shares arena word like workplace/promotion, drops psychology)
        psych_core_terms = {
            "narcissism",
            "narcissist",
            "narcissistic",
            "grandiose",
            "vulnerable",
            "covert",
            "overt",
            "ego",
            "shame",
            "maternal",
            "mother",
            "paternal",
            "father",
            "enmeshment",
            "enmeshing",
            "overprotection",
            "overvaluation",
            "coldness",
            "conditional",
            "false",
            "attachment",
            "boundary",
            "boundaries",
            "therapy",
            "therapeutic",
            "clinical",
            "oscillation",
            "oscillate",
            "guilt",
            "parenting",
            "parent",
            "daughters",
            "sons",
            "adolescent",
            "triad",
        }
        surface_arena_terms = {
            "workplace",
            "promotion",
            "corporate",
            "dating",
            "office",
            "career",
            "negotiation",
            "salary",
            "interview",
        }
        has_psych_core = bool(prompt_tokens & psych_core_terms)
        has_surface_arena = bool(prompt_tokens & surface_arena_terms)

        if has_surface_arena and not has_psych_core:
            surface_anchors = pick_anchors(
                "workplace_feedback_loops",
                "romantic_workplace_arenas",
                "romantic_control_loops",
            )
            return RelationGateResponse(
                causal_continuity=0.46,
                mechanistic_framing=0.62,
                domain_integrity=0.26,
                scope_discipline=0.55,
                operator=None,
                matched_anchor_ids=surface_anchors,
                diagnosis=(
                    "Surface lexical drift: borrows workplace/promotion vocabulary from the "
                    "ancestor arena without engaging narcissistic defenses or relational dynamics."
                ),
                reformulation_suggestions=[
                    (
                        "How do workplace managers enforce boundaries when grandiose vs. "
                        "vulnerable narcissistic employees react to a missed promotion?"
                    ),
                    (
                        "How does a missed workplace promotion trigger acute oscillation between "
                        "grandiose blame-shifting and covert stalling?"
                    ),
                ],
                usage=self._replay_usage(),
            )

        # 4. Domain Jump (zero overlap with envelope constructs or ancestor anchors)
        envelope_tokens = _tokenize(
            f"{request.thematic_envelope.domain} {request.thematic_envelope.core_phenomenon} "
            f"{' '.join(request.thematic_envelope.key_constructs)}"
        )
        matched_by_overlap = self._match_anchors_by_overlap(prompt, ancestor_anchors)
        if (
            not has_psych_core
            and not matched_by_overlap
            and len(prompt_tokens & envelope_tokens) < 2
        ):
            snippet = prompt[:64].rstrip(".?")
            return RelationGateResponse(
                causal_continuity=0.05,
                mechanistic_framing=0.80,
                domain_integrity=0.04,
                scope_discipline=0.60,
                operator=None,
                matched_anchor_ids=[],
                diagnosis=(
                    "Domain jump: prompt belongs to an unrelated technical or conceptual "
                    "domain with zero causal anchor overlap against the exploration DAG."
                ),
                reformulation_suggestions=[
                    f'Start an independent exploration thread: boom drill "{snippet}"',
                    (
                        "How does oscillation between grandiose and vulnerable states unfold "
                        "under acute status loss?"
                    ),
                    (
                        "How do identical maternal overprotection and coldness pathways diverge "
                        "between sons and daughters?"
                    ),
                ],
                usage=self._replay_usage(),
            )

        # 5. ACCEPT_DIRECT Pattern A: Grandiose <-> Vulnerable Oscillation under status loss
        if ("oscillat" in lower or "collapse" in lower) and (
            "grandiose" in lower
            or "vulnerable" in lower
            or "status" in lower
            or "ego" in lower
        ):
            return RelationGateResponse(
                causal_continuity=0.92,
                mechanistic_framing=0.92,
                domain_integrity=0.96,
                scope_discipline=0.88,
                operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                matched_anchor_ids=pick_anchors(
                    "grandiose_vulnerable_oscillation",
                    "shared_ego_threat",
                    "grandiose_vs_vulnerable",
                ),
                bridge_statement=(
                    "Direct micro-zoom into grandiose-vulnerable state oscillation triggered "
                    "by acute status loss at the shared ego threat hub."
                ),
                diagnosis="Strong direct continuation into mediator oscillation dynamics.",
                usage=self._replay_usage(),
            )

        # 6. ACCEPT_DIRECT Pattern B: Gender socialization divergence (sons vs. daughters)
        if ("daughter" in lower or "gender" in lower) and (
            "maternal" in lower
            or "overprotection" in lower
            or "coldness" in lower
            or "son" in lower
        ):
            return RelationGateResponse(
                causal_continuity=0.90,
                mechanistic_framing=0.88,
                domain_integrity=0.95,
                scope_discipline=0.88,
                operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
                matched_anchor_ids=pick_anchors(
                    "gender_socialization_caveat",
                    "maternal_overprotection",
                    "coldness_conditional_regard",
                ),
                bridge_statement=(
                    "Direct comparative expansion promoting the gender-socialization caveat "
                    "to contrast maternal overprotection and coldness across sons and daughters."
                ),
                diagnosis="Directly promotes an explicit caveat anchor from the root diagram.",
                usage=self._replay_usage(),
            )

        # 7. ACCEPT_BRIDGED Pattern A: Clinical / therapeutic intervention dismantling false self
        intervention_cues = (
            "intervention",
            "interventions",
            "therapeutic",
            "therapy",
            "modalit",
            "clinical",
            "dismantle",
            "heal",
            "repair",
            "treatment",
        )
        if any(cue in lower for cue in intervention_cues) and (
            "false self" in lower
            or "conditional" in lower
            or "narciss" in lower
            or "enmesh" in lower
            or "attachment" in lower
        ):
            return RelationGateResponse(
                causal_continuity=0.68,
                mechanistic_framing=0.84,
                domain_integrity=0.86,
                scope_discipline=0.76,
                operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
                matched_anchor_ids=pick_anchors(
                    "false_self",
                    "coldness_conditional_regard",
                    "grandiose_vs_vulnerable",
                ),
                bridge_statement=(
                    "Bridges from developmental etiology (False Self Construction forged under "
                    "Emotional Coldness & Conditional Regard) to targeted clinical repair "
                    "levers that restore authentic self-mirroring."
                ),
                diagnosis=(
                    "Adjacent etiology-to-intervention extension requiring an explicit bridge."
                ),
                usage=self._replay_usage(),
            )

        # 8. ACCEPT_BRIDGED Pattern B: Intergenerational parenting / fatherhood extension
        if (
            "parent their own" in lower
            or "intergenerational" in lower
            or "own children" in lower
        ) and (
            "enmesh" in lower
            or "passive father" in lower
            or "passive fathers" in lower
            or "father" in lower
            or "narciss" in lower
        ):
            return RelationGateResponse(
                causal_continuity=0.66,
                mechanistic_framing=0.82,
                domain_integrity=0.84,
                scope_discipline=0.76,
                operator=FollowUpOperator.MODERATOR_EXPANSION,
                matched_anchor_ids=pick_anchors(
                    "maternal_enmeshment",
                    "absent_passive_father_vacuum",
                    "absent_passive_father",
                    "intergenerational_parenting",
                ),
                bridge_statement=(
                    "Bridges from the Mother-Father-Son triad (Maternal Enmeshment paired with "
                    "Absent/Passive Father Vacuum) forward one generation to model how adult "
                    "sons repeat or interrupt those relational scripts with their own children."
                ),
                diagnosis="Adjacent intergenerational extension grounded in triad anchors.",
                usage=self._replay_usage(),
            )

        # 9. General heuristic fallback for other anchored domain prompts
        verified_overlap = matched_by_overlap or all_anchor_ids[:1]
        if has_psych_core and verified_overlap:
            bridged_cues = ("partner", "manager", "boundary", "repair", "therapy", "children")
            if any(word in lower for word in bridged_cues):
                return RelationGateResponse(
                    causal_continuity=0.66,
                    mechanistic_framing=0.80,
                    domain_integrity=0.82,
                    scope_discipline=0.74,
                    operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
                    matched_anchor_ids=verified_overlap[:3],
                    bridge_statement=(
                        f"Bridges from {', '.join(verified_overlap[:2])} into downstream "
                        f"relational repair and boundary dynamics."
                    ),
                    diagnosis="Valid adjacent causal extension within domain envelope.",
                    usage=self._replay_usage(),
                )
            return RelationGateResponse(
                causal_continuity=0.84,
                mechanistic_framing=0.82,
                domain_integrity=0.88,
                scope_discipline=0.80,
                operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                matched_anchor_ids=verified_overlap[:3],
                bridge_statement=(
                    f"Direct causal continuation anchored to {', '.join(verified_overlap[:2])}."
                ),
                diagnosis="Mechanistic continuation aligned with ancestor anchors.",
                usage=self._replay_usage(),
            )

        # Default weak relation
        return RelationGateResponse(
            causal_continuity=0.35,
            mechanistic_framing=0.55,
            domain_integrity=0.60,
            scope_discipline=0.55,
            operator=None,
            matched_anchor_ids=[],
            diagnosis=(
                "Weak causal link: prompt does not attach to a specific pathway, mediator, "
                "moderator, or outcome in the active exploration lineage."
            ),
            reformulation_suggestions=[
                (
                    "How does a protective father buffer maternal overvaluation and conditional "
                    "regard in sons?"
                ),
                (
                    "How do grandiose and vulnerable defenses diverge across romantic and "
                    "workplace arenas under ego threat?"
                ),
            ],
            usage=self._replay_usage(),
        )

    async def generate_node(
        self, request: GenerateNodeRequest
    ) -> GenerateNodeResponse:
        self._ensure_loaded()
        matched_id = self._match_corpus_node(request.canonical_prompt)

        if matched_id is not None:
            parsed = self._artifacts[matched_id]
            raw_html = self._raw_html[matched_id]
            return GenerateNodeResponse(
                thematic_envelope=PSYCHOLOGY_ENVELOPE,
                answer_markdown=parsed.answer_markdown,
                extracted_anchors=psychology_anchors_for_node(matched_id),
                candidate_followups=self._followups_for_corpus_node(matched_id),
                widget=None,
                raw_legacy_html=raw_html,
                fixed_node_id=matched_id,
                usage=self._replay_usage(),
            )

        return self._synthesize_novel_node(request)

    def _match_corpus_node(self, canonical_prompt: str) -> str | None:
        cleaned = canonical_prompt.strip()
        for node_id, artifact in self._artifacts.items():
            if artifact.prompt.strip().lower() == cleaned.lower():
                return node_id
        best_id: str | None = None
        best_sim = 0.0
        for node_id, artifact in self._artifacts.items():
            sim = _token_jaccard(cleaned, artifact.prompt)
            if sim > best_sim:
                best_sim = sim
                best_id = node_id
        if best_id is not None and best_sim >= 0.78:
            return best_id
        return None

    def _followups_for_corpus_node(self, node_id: str) -> list[FollowUpSuggestion]:
        father_prompt = (
            self._artifacts[FATHER_TRIAD_ID].prompt
            if FATHER_TRIAD_ID in self._artifacts
            else (
                "How does a father's presence, absence, passivity, or own narcissism "
                "interact with maternal parenting styles in shaping narcissism in sons?"
            )
        )
        bif_prompt = (
            self._artifacts[BIFURCATION_ID].prompt
            if BIFURCATION_ID in self._artifacts
            else (
                "Compare how grandiose narcissism and vulnerable (covert) narcissism "
                "show up differently in men's romantic and workplace relationships."
            )
        )

        if node_id == ROOT_CORPUS_ID:
            return [
                FollowUpSuggestion(
                    suggestion_id="root_to_father_triad",
                    title="Father Stance x Maternal Style Family Triad",
                    prompt=father_prompt,
                    operator=FollowUpOperator.MODERATOR_EXPANSION,
                    anchor_ids=[
                        "paternal_care_buffer",
                        "absent_passive_father",
                        "maternal_enmeshment",
                    ],
                    target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                    rationale=(
                        "Promotes the root's paternal care buffer and absent-father vacuum "
                        "caveats into an interactive Mother x Father triad."
                    ),
                    specific_domain_value=0.96,
                    causal_anchor_strength=0.97,
                    diagram_suitability=0.95,
                ),
                FollowUpSuggestion(
                    suggestion_id="root_to_phenotype_bifurcation",
                    title="Grandiose vs. Vulnerable in Romantic & Workplace Arenas",
                    prompt=bif_prompt,
                    operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
                    anchor_ids=["grandiose_vs_vulnerable", "romantic_workplace_arenas"],
                    target_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                    rationale=(
                        "Promotes the root's terminal grandiose/vulnerable split across "
                        "dating and workplace arenas into a dual-branch bifurcation flow."
                    ),
                    specific_domain_value=0.94,
                    causal_anchor_strength=0.95,
                    diagram_suitability=0.94,
                ),
                FollowUpSuggestion(
                    suggestion_id="root_to_gender_divergence",
                    title="Gender Socialization Divergence (Sons vs. Daughters)",
                    prompt=(
                        "How do identical maternal overprotection and coldness pathways "
                        "diverge between sons and daughters under gendered socialization?"
                    ),
                    operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
                    anchor_ids=[
                        "gender_socialization_caveat",
                        "maternal_overprotection",
                        "coldness_conditional_regard",
                    ],
                    target_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                    rationale=(
                        "Expands the root's gender-socialization caveat comparing overt "
                        "masculine armor versus inward-turning shame."
                    ),
                    specific_domain_value=0.89,
                    causal_anchor_strength=0.91,
                    diagram_suitability=0.88,
                ),
            ]

        if node_id == FATHER_TRIAD_ID:
            return [
                FollowUpSuggestion(
                    suggestion_id="triad_to_adolescent_ambush",
                    title="The Adolescent Ambush Developmental Shift",
                    prompt=(
                        "How does the adolescent ambush of a narcissistic father shift from "
                        "early low-warmth detachment to controlling prestige-monitoring?"
                    ),
                    operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                    anchor_ids=["adolescent_ambush", "narcissistic_father_trophy"],
                    target_topology=DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE,
                    rationale="Zooms into the infancy-to-adolescence control inversion loop.",
                    specific_domain_value=0.92,
                    causal_anchor_strength=0.94,
                    diagram_suitability=0.90,
                ),
                FollowUpSuggestion(
                    suggestion_id="triad_to_intergenerational",
                    title="Intergenerational Fatherhood & Breaking Disorganized Cycles",
                    prompt=(
                        "How do adult sons of enmeshing mothers and passive or narcissistic "
                        "fathers break disorganized attachment cycles when parenting?"
                    ),
                    operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
                    anchor_ids=[
                        "dual_narcissism_disorganized",
                        "intergenerational_parenting",
                        "protective_third_father",
                    ],
                    target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                    rationale=(
                        "Extends the family triad forward one generation with repair levers."
                    ),
                    specific_domain_value=0.90,
                    causal_anchor_strength=0.91,
                    diagram_suitability=0.88,
                ),
                FollowUpSuggestion(
                    suggestion_id="triad_to_bifurcation",
                    title="Grandiose vs. Vulnerable in Romantic & Workplace Arenas",
                    prompt=bif_prompt,
                    operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
                    anchor_ids=["father_hunger", "avoidant_attachment"],
                    target_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                    rationale=(
                        "Connects triad outcome meters to adult romantic and workplace dynamics."
                    ),
                    specific_domain_value=0.88,
                    causal_anchor_strength=0.88,
                    diagram_suitability=0.92,
                ),
            ]

        return [
            FollowUpSuggestion(
                suggestion_id="bif_to_oscillation",
                title="Acute Status-Loss State Oscillation Loop",
                prompt=(
                    "How does oscillation between grandiose and vulnerable states unfold "
                    "when a narcissistic man faces acute status loss?"
                ),
                operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                anchor_ids=["grandiose_vulnerable_oscillation", "shared_ego_threat"],
                target_topology=DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE,
                rationale="Zooms into intra-individual state switching under ego collapse.",
                specific_domain_value=0.94,
                causal_anchor_strength=0.96,
                diagram_suitability=0.93,
            ),
            FollowUpSuggestion(
                suggestion_id="bif_to_boundary_enforcement",
                title="Partner & Manager Boundary Enforcement Mechanics",
                prompt=(
                    "How do romantic partners and workplace managers enforce durable "
                    "boundaries against covert guilt-collapse versus overt counterattacks?"
                ),
                operator=FollowUpOperator.COMPARATIVE_INTERVENTION,
                anchor_ids=[
                    "overt_counterattack",
                    "covert_guilt_collapse",
                    "romantic_control_loops",
                    "workplace_feedback_loops",
                ],
                target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                rationale=(
                    "Models counter-maneuvers neutralizing overt and covert control loops."
                ),
                specific_domain_value=0.91,
                causal_anchor_strength=0.93,
                diagram_suitability=0.90,
            ),
            FollowUpSuggestion(
                suggestion_id="bif_to_father_triad",
                title="Tracing Adult Bifurcation Back to the Family Triad",
                prompt=father_prompt,
                operator=FollowUpOperator.MODERATOR_EXPANSION,
                anchor_ids=["antagonistic_core", "shared_ego_threat"],
                target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                rationale=(
                    "Traces adult defensive phenotypes upstream to parental triad interactions."
                ),
                specific_domain_value=0.87,
                causal_anchor_strength=0.86,
                diagram_suitability=0.90,
            ),
        ]

    def _synthesize_novel_node(
        self, request: GenerateNodeRequest
    ) -> GenerateNodeResponse:
        prompt = request.canonical_prompt.strip()
        lower = prompt.lower()
        envelope = request.thematic_envelope or PSYCHOLOGY_ENVELOPE

        if any(k in lower for k in ("intervent", "therap", "false self", "repair")):
            topology = DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE
            title = "Clinical Repair Levers for the Conditional-Regard False Self"
            controls = (
                "Conditional Performance Loop",
                "Empathic Mirroring",
                "Baseline Split",
            )
            nodes = ("Conditional Regard Trigger", "False Self Armor", "Authentic Agency")
            anchors = [
                CausalAnchor(
                    anchor_id="therapeutic_alliance_mirroring",
                    label="Non-Conditional Therapeutic Mirroring",
                    kind="moderator",
                    summary="Consistent empathic attunement decoupled from status performance.",
                ),
                CausalAnchor(
                    anchor_id="shame_tolerance_window",
                    label="Shame Tolerance & Affect Regulation",
                    kind="mediator",
                    summary=(
                        "Capacity to stay present with ordinary imperfection without collapse."
                    ),
                ),
                CausalAnchor(
                    anchor_id="false_self_deconstruction",
                    label="False Self Deconstruction",
                    kind="mechanism",
                    summary="Gradual dismantling of performative armor forged in childhood.",
                ),
                CausalAnchor(
                    anchor_id="earned_secure_agency",
                    label="Earned Secure Agency",
                    kind="outcome",
                    summary=(
                        "Stable self-worth anchored in reality-tested competence and mutuality."
                    ),
                ),
            ]
        elif "oscillat" in lower or "status loss" in lower:
            topology = DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE
            title = "Grandiose-Vulnerable Oscillation Under Acute Status Loss"
            controls = (
                "Acute Ego Injury",
                "Grounded Reality Check",
                "Baseline Equilibrium",
            )
            nodes = ("Grandiose Inflation", "Acute Status Injury", "Vulnerable Collapse")
            anchors = [
                CausalAnchor(
                    anchor_id="acute_status_injury",
                    label="Acute Status Injury Trigger",
                    kind="pathway",
                    summary="Public demotion, rejection, or exposure puncturing grandiose armor.",
                ),
                CausalAnchor(
                    anchor_id="shame_flood_cascade",
                    label="Shame-Flood Cascade",
                    kind="mediator",
                    summary=(
                        "Rapid autonomic collapse switching outward bravado to inward despair."
                    ),
                ),
                CausalAnchor(
                    anchor_id="rebound_grandiosity",
                    label="Compensatory Grandiose Rebound",
                    kind="mechanism",
                    summary=(
                        "Reframing narratives and status-seeking used to escape vulnerable shame."
                    ),
                ),
                CausalAnchor(
                    anchor_id="oscillation_stabilizer",
                    label="Reality-Tested Stabilization",
                    kind="moderator",
                    summary="Grounded feedback loops preventing extreme state swings.",
                ),
            ]
        else:
            topology = request.preferred_topology or DiagramTopology.SYSTEMIC_INTERACTION_TRIAD
            title = f"Interactive Causal Dynamics: {prompt[:54]}"
            controls = ("Amplified Pathway", "Protective Moderator", "Balanced Baseline")
            nodes = ("Upstream Context", "Core Regulatory Loop", "Downstream Pattern")
            slug = re.sub(r"[^a-z0-9]+", "_", lower).strip("_")[:20] or "custom"
            anchors = [
                CausalAnchor(
                    anchor_id=f"{slug}_pathway",
                    label="Amplified Pathway",
                    kind="pathway",
                    summary="Primary driver propagating relational tension into the core loop.",
                ),
                CausalAnchor(
                    anchor_id=f"{slug}_mediator",
                    label="Core Regulatory Loop",
                    kind="mediator",
                    summary="Internal adaptive or defensive mediation under stress.",
                ),
                CausalAnchor(
                    anchor_id=f"{slug}_moderator",
                    label="Protective Moderator",
                    kind="moderator",
                    summary="Boundary or relational buffer reducing escalation gain.",
                ),
                CausalAnchor(
                    anchor_id=f"{slug}_outcome",
                    label="Downstream Pattern",
                    kind="outcome",
                    summary="Observable behavioral trajectory emerging from the loop.",
                ),
            ]

        widget = synthesize_portable_widget(
            title=title,
            topology=topology,
            control_labels=controls,
            node_titles=nodes,
        )
        answer = synthesize_five_movement_answer(
            prompt=prompt,
            bridge_statement=request.bridge_statement,
            control_labels=controls,
            mechanism_headings=(
                f"{nodes[0]} to {nodes[1]} (The Escalation Circuit)",
                f"{controls[1]} and {nodes[2]} (The Repair Axis)",
            ),
        )

        followups = [
            FollowUpSuggestion(
                suggestion_id=f"{anchors[0].anchor_id}_zoom",
                title=f"Micro-Zoom: {anchors[1].label}",
                prompt=(
                    f"How does {anchors[1].label} shift minute-by-minute when "
                    f"{anchors[0].label} collides with acute relational stress?"
                ),
                operator=FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                anchor_ids=[anchors[0].anchor_id, anchors[1].anchor_id],
                target_topology=DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE,
                rationale="Zooms into the internal regulatory state machine.",
                specific_domain_value=0.90,
                causal_anchor_strength=0.92,
                diagram_suitability=0.90,
            ),
            FollowUpSuggestion(
                suggestion_id=f"{anchors[2].anchor_id}_mod",
                title=f"Moderator Triad: {anchors[2].label}",
                prompt=(
                    f"How do external relational boundaries amplify or undercut "
                    f"{anchors[2].label} in sustaining {anchors[3].label}?"
                ),
                operator=FollowUpOperator.MODERATOR_EXPANSION,
                anchor_ids=[anchors[2].anchor_id, anchors[3].anchor_id],
                target_topology=DiagramTopology.SYSTEMIC_INTERACTION_TRIAD,
                rationale="Adds an external relational moderator axis.",
                specific_domain_value=0.88,
                causal_anchor_strength=0.90,
                diagram_suitability=0.89,
            ),
            FollowUpSuggestion(
                suggestion_id=f"{anchors[3].anchor_id}_arena",
                title="Cross-Arena Divergence Under Pressure",
                prompt=(
                    f"How does {anchors[3].label} diverge across intimate romantic "
                    f"partnerships versus high-stakes workplace hierarchies?"
                ),
                operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
                anchor_ids=[anchors[3].anchor_id],
                target_topology=DiagramTopology.DUAL_BRANCH_BIFURCATION,
                rationale="Contrasts outcome trajectories across two real-world arenas.",
                specific_domain_value=0.86,
                causal_anchor_strength=0.87,
                diagram_suitability=0.91,
            ),
        ]

        node_id = generate_node_id(deterministic_seed=f"replay:{prompt}")
        return GenerateNodeResponse(
            thematic_envelope=envelope,
            answer_markdown=answer,
            extracted_anchors=anchors,
            candidate_followups=followups,
            widget=widget,
            raw_legacy_html=None,
            fixed_node_id=node_id,
            usage=self._replay_usage(),
        )

    @staticmethod
    def _match_anchors_by_overlap(
        prompt: str,
        anchors: dict[str, CausalAnchor],
    ) -> list[str]:
        p_tokens = {t for t in _tokenize(prompt) if len(t) >= 4}
        scored: list[tuple[int, str]] = []
        for aid, anchor in anchors.items():
            text = f"{aid.replace('_', ' ')} {anchor.label} {anchor.summary}"
            a_tokens = {t for t in _tokenize(text) if len(t) >= 4}
            overlap = len(p_tokens & a_tokens)
            if overlap >= 1:
                scored.append((overlap, aid))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [aid for _, aid in scored[:3]]

    def _replay_usage(self) -> TokenUsage:
        return TokenUsage(
            backend=self.name,
            model="replay-corpus-v1",
            thinking_level=self.config.thinking_level,
            input_tokens=0,
            output_tokens=0,
            thinking_tokens=0,
            duration_seconds=0.001,
        )
