"""DrillDownEngine: 12-state FSM orchestrator for seed, gate, repair, and DAG persistence."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from boom_drill.backends.base import (
    ArtifactValidationError,
    BoomDrillError,
    FollowUpCardinalityError,
    NeonBackend,
)
from boom_drill.backends.replay import (
    BIFURCATION_ID,
    FATHER_TRIAD_ID,
    PSYCHOLOGY_ENVELOPE,
    ROOT_CORPUS_ID,
    psychology_anchors_for_node,
)
from boom_drill.corpus.parser import (
    artifact_filename,
    generate_node_id,
    parse_artifact_file,
    parse_artifact_text,
)
from boom_drill.engine.followup_ranker import rank_and_select_followups, tokenize_text
from boom_drill.engine.relation_gate import RelationGate
from boom_drill.engine.seed import clean_seed_input, is_single_word_seed
from boom_drill.html.document import entries_from_session
from boom_drill.html.packer import pack_portable_artifact
from boom_drill.html.validator import validate_artifact_html
from boom_drill.linux.fs import atomic_write_bytes
from boom_drill.models.domain import (
    ArtifactFlavor,
    CausalAnchor,
    DiagramArtifactMeta,
    DiagramTopology,
    ExplorationEdge,
    ExplorationNode,
    ExplorationSession,
    FollowUpOperator,
    GenerateNodeRequest,
    InputKind,
    ParsedArtifact,
    RejectedAttempt,
    RelationDecision,
    RelationDecisionKind,
    SeedExpandRequest,
    SeedExpansion,
    SessionState,
    ThematicEnvelope,
    ValidationIssue,
    ValidationReport,
)
from boom_drill.session.graph import (
    add_node_to_session,
    ancestor_chain,
    move_cursor,
    record_rejected_attempt,
    to_ancestor_summaries,
)
from boom_drill.session.store import (
    SessionStore,
    build_collection_summary,
    rebuild_public_root_index,
    sanitize_collection_slug,
    validate_collection_slug,
)


class DrillStepResult(BaseModel):
    """Structured outcome returned by DrillDownEngine step operations."""

    model_config = ConfigDict(extra="forbid")

    outcome: Literal["generated", "seed_candidates", "rejected", "backtracked"]
    node: ExplorationNode | None = None
    seed_expansion: SeedExpansion | None = None
    relation_decision: RelationDecision | None = None
    validation_report: ValidationReport | None = None
    document_path: Path | None = None
    public_index_path: Path | None = None


class DrillDownEngine:
    """Finite-state exploration orchestrator wiring backend, gate, validator, and store."""

    def __init__(
        self,
        backend: NeonBackend,
        store: SessionStore,
        *,
        out_dir: Path | None = None,
        offline_html: bool = False,
        max_repair_attempts: int = 1,
        relation_gate: RelationGate | None = None,
        public_root: Path | None = None,
        collection_slug: str | None = None,
    ) -> None:
        self.backend = backend
        self.store = store
        self.out_dir = Path(out_dir) if out_dir is not None else None
        self.offline_html = offline_html
        self.max_repair_attempts = max(0, max_repair_attempts)
        self.relation_gate = relation_gate or RelationGate()
        self.public_root = Path(public_root) if public_root is not None else None
        self.collection_slug = (
            validate_collection_slug(collection_slug)
            if collection_slug is not None
            else None
        )
        self.last_document_path: Path | None = None
        self.last_public_index_path: Path | None = None

    def create_session(self, *, session_id: str | None = None) -> ExplorationSession:
        """Create and persist a fresh IDLE exploration session."""
        now = datetime.now(UTC)
        sid = session_id or generate_node_id()
        session = ExplorationSession(
            session_id=sid,
            state=SessionState.IDLE,
            created_at=now,
            updated_at=now,
        )
        self.store.save(session)
        return session

    def import_corpus_session(
        self,
        corpus_dir: Path,
        root_node_id: str | None = None,
        *,
        session_id: str | None = None,
    ) -> ExplorationSession:
        """Import `interactive_visual_im_*.html` corpus files into a persisted DAG session."""
        corpus_path = Path(corpus_dir).expanduser().resolve()
        if not corpus_path.is_dir():
            raise BoomDrillError(f"Corpus directory does not exist: {corpus_path}")

        html_files = sorted(corpus_path.glob("interactive_visual_im_*.html"))
        if not html_files:
            raise BoomDrillError(
                f"No interactive_visual_im_*.html artifacts found in {corpus_path}"
            )

        parsed_by_id: dict[str, ParsedArtifact] = {}
        file_by_id: dict[str, Path] = {}
        for path in html_files:
            parsed = parse_artifact_file(path)
            parsed_by_id[parsed.node_id] = parsed
            file_by_id[parsed.node_id] = path

        chosen_root_id = self._choose_corpus_root(parsed_by_id, root_node_id)
        root_parsed = parsed_by_id[chosen_root_id]

        now = datetime.now(UTC)
        sid = session_id or generate_node_id()
        envelope = self._build_corpus_envelope(chosen_root_id, root_parsed)
        session = ExplorationSession(
            session_id=sid,
            thematic_envelope=envelope,
            state=SessionState.IDLE,
            created_at=now,
            updated_at=now,
        )

        # Add root node (depth 0)
        root_anchors = self._extract_corpus_anchors(root_parsed)
        root_node = self._make_imported_node(
            parsed=root_parsed,
            source_path=file_by_id[chosen_root_id],
            parent_id=None,
            depth=0,
            anchors=root_anchors,
            created_at=now,
        )
        add_node_to_session(session, root_node, edge=None)

        # Attach remaining artifacts as depth-1 children of root
        child_ids = [nid for nid in sorted(parsed_by_id) if nid != chosen_root_id]
        for child_id in child_ids:
            child_parsed = parsed_by_id[child_id]
            child_anchors = self._extract_corpus_anchors(child_parsed)
            child_node = self._make_imported_node(
                parsed=child_parsed,
                source_path=file_by_id[child_id],
                parent_id=chosen_root_id,
                depth=1,
                anchors=child_anchors,
                created_at=now,
            )
            operator, matched_ids, bridge = self._infer_corpus_edge(
                root_anchors=root_anchors,
                child_parsed=child_parsed,
            )
            edge = ExplorationEdge(
                source_id=chosen_root_id,
                target_id=child_id,
                operator=operator,
                matched_anchor_ids=matched_ids,
                bridge_statement=bridge,
                coherence_score=1.0,
            )
            add_node_to_session(session, child_node, edge=edge)

        # Place active cursor cleanly at root so user can inspect or branch immediately.
        move_cursor(session, chosen_root_id)
        session.state = SessionState.AWAIT_NEXT_ACTION
        session.updated_at = datetime.now(UTC)
        self.store.save(session)
        effective_out_dir = self._effective_out_dir(session, fallback_hint=corpus_path.name)
        self._compile_session_document(
            session,
            effective_out_dir=effective_out_dir,
            fallback_hint=corpus_path.name,
        )
        return session

    async def start_root(
        self,
        session: ExplorationSession,
        raw_input: str,
        *,
        auto_expand: bool = False,
        selected_seed_rank: int | None = None,
    ) -> DrillStepResult:
        """Start an exploration session from either a single word seed or a full root prompt."""
        if session.root_node_id is not None:
            raise BoomDrillError(
                f"Session {session.session_id} already has root node {session.root_node_id}."
            )

        cleaned_raw = raw_input.strip()
        if not cleaned_raw:
            raise BoomDrillError("Root prompt or seed word cannot be empty.")

        session.state = SessionState.INGEST_INPUT

        if is_single_word_seed(cleaned_raw):
            seed_word = clean_seed_input(cleaned_raw)
            session.state = SessionState.EXPAND_SINGLE_WORD_SEED
            expand_resp = await self.backend.expand_seed(
                SeedExpandRequest(seed_word=seed_word)
            )
            expansion = SeedExpansion(
                seed_word=expand_resp.seed_word,
                candidates=expand_resp.candidates,
            )

            if selected_seed_rank is None and not auto_expand:
                session.updated_at = datetime.now(UTC)
                self.store.save(session)
                return DrillStepResult(
                    outcome="seed_candidates",
                    seed_expansion=expansion,
                )

            rank_to_use = selected_seed_rank if selected_seed_rank is not None else 1
            return await self.confirm_seed_selection(
                session,
                expansion,
                selected_rank=rank_to_use,
                raw_seed_input=cleaned_raw,
            )

        return await self._generate_and_commit_node(
            session=session,
            input_kind=InputKind.ROOT_PROMPT,
            raw_user_input=cleaned_raw,
            canonical_prompt=cleaned_raw,
            parent_node=None,
            seed_expansion=None,
            relation_decision=None,
            bridge_statement=None,
            preferred_topology=None,
            edge_operator=None,
            edge_matched_anchors=[],
            edge_bridge_statement="",
            edge_coherence_score=None,
        )

    async def confirm_seed_selection(
        self,
        session: ExplorationSession,
        expansion: SeedExpansion,
        *,
        selected_rank: int | None = None,
        custom_framing: str | None = None,
        raw_seed_input: str | None = None,
    ) -> DrillStepResult:
        """Complete root generation after presenting single-word seed candidates."""
        if custom_framing is not None and custom_framing.strip():
            framing = custom_framing.strip()
            updated_expansion = expansion.model_copy(
                update={"selected_rank": None, "custom_override": framing}
            )
            return await self._generate_and_commit_node(
                session=session,
                input_kind=InputKind.SINGLE_WORD_SEED,
                raw_user_input=raw_seed_input or expansion.seed_word,
                canonical_prompt=framing,
                parent_node=None,
                seed_expansion=updated_expansion,
                relation_decision=None,
                bridge_statement=None,
                preferred_topology=None,
                edge_operator=None,
                edge_matched_anchors=[],
                edge_bridge_statement="",
                edge_coherence_score=None,
            )

        rank = selected_rank if selected_rank is not None else 1
        if not (1 <= rank <= len(expansion.candidates)):
            raise ValueError(
                f"selected_rank must be between 1 and {len(expansion.candidates)}, got {rank}"
            )
        chosen = next(
            (cand for cand in expansion.candidates if cand.rank == rank),
            expansion.candidates[rank - 1],
        )
        updated_expansion = expansion.model_copy(
            update={"selected_rank": chosen.rank, "custom_override": None}
        )
        return await self._generate_and_commit_node(
            session=session,
            input_kind=InputKind.SINGLE_WORD_SEED,
            raw_user_input=raw_seed_input or expansion.seed_word,
            canonical_prompt=chosen.canonical_prompt,
            parent_node=None,
            seed_expansion=updated_expansion,
            relation_decision=None,
            bridge_statement=None,
            preferred_topology=chosen.recommended_topology,
            edge_operator=None,
            edge_matched_anchors=[],
            edge_bridge_statement="",
            edge_coherence_score=None,
        )

    async def select_followup(
        self,
        session: ExplorationSession,
        index_1_based: int,
    ) -> DrillStepResult:
        """Advance the DAG by selecting one of the active node's 2..3 curated follow-ups."""
        parent = self._require_cursor_node(session)
        if not (1 <= index_1_based <= len(parent.followups)):
            raise ValueError(
                f"Follow-up index must be between 1 and {len(parent.followups)}, "
                f"got {index_1_based}."
            )
        suggestion = parent.followups[index_1_based - 1]
        session.state = SessionState.INGEST_INPUT

        return await self._generate_and_commit_node(
            session=session,
            input_kind=InputKind.SUGGESTED_FOLLOWUP,
            raw_user_input=suggestion.prompt,
            canonical_prompt=suggestion.prompt,
            parent_node=parent,
            seed_expansion=None,
            relation_decision=None,
            bridge_statement=suggestion.rationale,
            preferred_topology=suggestion.target_topology,
            edge_operator=suggestion.operator,
            edge_matched_anchors=list(suggestion.anchor_ids),
            edge_bridge_statement=suggestion.rationale,
            edge_coherence_score=1.0,
        )

    async def submit_custom_followup(
        self,
        session: ExplorationSession,
        custom_prompt: str,
    ) -> DrillStepResult:
        """Route a custom follow-up through the Hybrid Relation Gate before generation."""
        parent = self._require_cursor_node(session)
        session.state = SessionState.INGEST_INPUT
        session.state = SessionState.EVALUATE_RELATION_GATE

        decision = await self.relation_gate.evaluate(self.backend, session, custom_prompt)

        if decision.decision == RelationDecisionKind.REJECT:
            assert decision.rejection is not None
            session.state = SessionState.REJECTION_FEEDBACK
            attempt = RejectedAttempt(
                raw_prompt=custom_prompt,
                parent_node_id=parent.node_id,
                rejection=decision.rejection,
                timestamp=datetime.now(UTC),
            )
            record_rejected_attempt(session, attempt)
            session.state = SessionState.AWAIT_NEXT_ACTION
            session.updated_at = datetime.now(UTC)
            self.store.save(session)
            return DrillStepResult(
                outcome="rejected",
                node=None,
                relation_decision=decision,
            )

        if decision.decision == RelationDecisionKind.ACCEPT_BRIDGED:
            session.state = SessionState.SYNTHESIZE_BRIDGE
            canonical = decision.bridged_prompt or custom_prompt.strip()
        else:
            canonical = custom_prompt.strip()

        operator = decision.operator or FollowUpOperator.MEDIATOR_MICRO_ZOOM
        bridge = decision.bridge_statement or ""

        return await self._generate_and_commit_node(
            session=session,
            input_kind=InputKind.CUSTOM_FOLLOWUP,
            raw_user_input=custom_prompt,
            canonical_prompt=canonical,
            parent_node=parent,
            seed_expansion=None,
            relation_decision=decision,
            bridge_statement=bridge or None,
            preferred_topology=None,
            edge_operator=operator,
            edge_matched_anchors=list(decision.matched_anchor_ids),
            edge_bridge_statement=bridge,
            edge_coherence_score=decision.scores.composite,
        )

    def backtrack(self, session: ExplorationSession, node_id: str) -> ExplorationNode:
        """Move the active cursor to any existing node in the exploration DAG."""
        session.state = SessionState.BACKTRACK_CURSOR
        node = move_cursor(session, node_id)
        session.state = SessionState.AWAIT_NEXT_ACTION
        session.updated_at = datetime.now(UTC)
        self.store.save(session)
        return node

    async def _generate_and_commit_node(
        self,
        *,
        session: ExplorationSession,
        input_kind: InputKind,
        raw_user_input: str,
        canonical_prompt: str,
        parent_node: ExplorationNode | None,
        seed_expansion: SeedExpansion | None,
        relation_decision: RelationDecision | None,
        bridge_statement: str | None,
        preferred_topology: DiagramTopology | None,
        edge_operator: FollowUpOperator | None,
        edge_matched_anchors: list[str],
        edge_bridge_statement: str,
        edge_coherence_score: float | None,
    ) -> DrillStepResult:
        ancestors = (
            to_ancestor_summaries(ancestor_chain(session, parent_node.node_id))
            if parent_node is not None
            else []
        )
        visited_prompts = [node.canonical_prompt for node in session.nodes.values()]
        repair_feedback: list[ValidationIssue] = []

        last_report: ValidationReport | None = None

        for attempt in range(self.max_repair_attempts + 1):
            session.state = SessionState.GENERATE_ARTIFACT
            request = GenerateNodeRequest(
                canonical_prompt=canonical_prompt,
                thematic_envelope=session.thematic_envelope,
                ancestors=ancestors,
                visited_prompts=visited_prompts,
                bridge_statement=bridge_statement,
                preferred_topology=preferred_topology,
                repair_feedback=repair_feedback,
                offline_html=self.offline_html,
            )

            try:
                response = await self.backend.generate_node(request)
            except Exception:
                self._restore_state_after_error(session)
                raise

            session.state = SessionState.VALIDATE_AND_PACK_ARTIFACT
            node_id = response.fixed_node_id or generate_node_id()
            # Avoid accidental node_id collision in the same session when revisiting
            if node_id in session.nodes and response.fixed_node_id is None:
                node_id = generate_node_id()

            if response.raw_legacy_html is not None:
                html_text = response.raw_legacy_html
                expected_flavor = ArtifactFlavor.LEGACY_LUMINOUS
            else:
                if response.widget is None:
                    self._restore_state_after_error(session)
                    raise ArtifactValidationError(
                        "Backend returned neither a GeneratedWidgetPayload nor raw_legacy_html."
                    )
                html_text = pack_portable_artifact(
                    node_id=node_id,
                    canonical_prompt=canonical_prompt,
                    answer_markdown=response.answer_markdown,
                    widget=response.widget,
                    offline_html=self.offline_html,
                )
                expected_flavor = ArtifactFlavor.PORTABLE_V1

            report = validate_artifact_html(html_text, expected_flavor=expected_flavor)
            last_report = report

            if not report.passed:
                error_issues = [
                    issue for issue in report.issues if issue.severity == "error"
                ]
                if attempt < self.max_repair_attempts:
                    repair_feedback = error_issues
                    continue
                self._restore_state_after_error(session)
                summary = "; ".join(
                    f"{i.check_id}: {i.message}" for i in error_issues[:5]
                )
                raise ArtifactValidationError(
                    f"Generated artifact failed validation after {attempt + 1} attempt(s): "
                    f"{summary}",
                    report=report,
                )

            try:
                ranked_followups = rank_and_select_followups(
                    candidates=response.candidate_followups,
                    anchors=response.extracted_anchors,
                    visited_prompts=[*visited_prompts, canonical_prompt],
                    target_count=3,
                )
            except FollowUpCardinalityError as exc:
                if attempt < self.max_repair_attempts:
                    repair_feedback = [
                        ValidationIssue(
                            check_id="FOLLOWUP_CARDINALITY",
                            severity="error",
                            message=(
                                "Provide 3 to 5 distinct non-duplicate candidate_followups "
                                "anchored to extracted_anchors across distinct operators."
                            ),
                        )
                    ]
                    continue
                self._restore_state_after_error(session)
                raise exc

            # All validation & cardinality checks passed -> persist HTML atomically!
            slug_hint = (
                (seed_expansion.seed_word if seed_expansion is not None else None)
                or response.thematic_envelope.seed_word
                or response.thematic_envelope.domain
            )
            effective_out_dir = self._effective_out_dir(session, fallback_hint=slug_hint)
            artifact_path = self.store.write_artifact_html(
                session.session_id,
                node_id,
                html_text,
                out_dir=effective_out_dir,
            )
            parsed = parse_artifact_text(
                html_text,
                artifact_filename(node_id),
                source_path=artifact_path,
            )

            diagram_meta = DiagramArtifactMeta(
                node_id=parsed.node_id,
                filename=parsed.filename,
                artifact_path=str(artifact_path),
                sha256=parsed.sha256,
                flavor=parsed.flavor,
                title=parsed.title,
                topology=(
                    response.widget.topology
                    if response.widget is not None
                    else parsed.topology
                ),
                viewbox=parsed.viewbox,
                control_labels=(
                    response.widget.control_labels
                    if response.widget is not None
                    else parsed.control_labels
                ),
                state_key="viz.state",
                byte_size=parsed.byte_size,
            )

            now = datetime.now(UTC)
            node = ExplorationNode(
                node_id=parsed.node_id,
                parent_id=parent_node.node_id if parent_node is not None else None,
                depth=(parent_node.depth + 1) if parent_node is not None else 0,
                input_kind=input_kind,
                raw_user_input=raw_user_input,
                canonical_prompt=parsed.prompt,
                seed_expansion=seed_expansion,
                relation_decision=relation_decision,
                answer_markdown=parsed.answer_markdown,
                answer_anatomy=parsed.answer_anatomy,
                diagram_meta=diagram_meta,
                extracted_anchors=response.extracted_anchors,
                followups=ranked_followups,
                usage=response.usage,
                created_at=now,
            )

            edge: ExplorationEdge | None = None
            if parent_node is not None:
                edge = ExplorationEdge(
                    source_id=parent_node.node_id,
                    target_id=node.node_id,
                    operator=edge_operator or FollowUpOperator.MEDIATOR_MICRO_ZOOM,
                    matched_anchor_ids=edge_matched_anchors,
                    bridge_statement=edge_bridge_statement,
                    coherence_score=edge_coherence_score,
                )

            self._update_thematic_envelope(
                session=session,
                response_envelope=response.thematic_envelope,
                seed_expansion=seed_expansion,
            )
            add_node_to_session(session, node, edge=edge)
            session.state = SessionState.PRESENT_AND_PREVIEW
            session.state = SessionState.AWAIT_NEXT_ACTION
            session.updated_at = datetime.now(UTC)
            self.store.save(session)
            document_path, public_index_path = self._compile_session_document(
                session,
                effective_out_dir=effective_out_dir,
                fallback_hint=slug_hint,
            )

            final_report = report.model_copy(update={"artifact_path": str(artifact_path)})
            return DrillStepResult(
                outcome="generated",
                node=node,
                seed_expansion=seed_expansion,
                relation_decision=relation_decision,
                validation_report=final_report,
                document_path=document_path,
                public_index_path=public_index_path,
            )

        raise ArtifactValidationError(
            "Artifact generation exhausted repair loop without producing valid HTML.",
            report=last_report,
        )

    def _resolve_collection_slug(
        self,
        session: ExplorationSession,
        *,
        fallback_hint: str | None = None,
    ) -> str:
        if self.collection_slug is not None:
            return self.collection_slug
        env = session.thematic_envelope
        candidate = (
            (env.seed_word if env is not None and env.seed_word else None)
            or fallback_hint
            or (env.domain if env is not None and env.domain else None)
            or session.session_id
        )
        self.collection_slug = sanitize_collection_slug(candidate, fallback=session.session_id)
        return self.collection_slug

    def _effective_out_dir(
        self,
        session: ExplorationSession,
        *,
        fallback_hint: str | None = None,
    ) -> Path | None:
        if self.out_dir is not None:
            return self.out_dir
        if self.public_root is not None:
            slug = self._resolve_collection_slug(session, fallback_hint=fallback_hint)
            return self.public_root / slug
        return None

    def _compile_session_document(
        self,
        session: ExplorationSession,
        *,
        effective_out_dir: Path | None,
        fallback_hint: str | None = None,
    ) -> tuple[Path, Path | None]:
        doc_path = self.store.write_session_document(
            session,
            out_dir=effective_out_dir,
            offline_html=self.offline_html,
        )
        pub_index_path: Path | None = None

        if self.public_root is not None:
            slug = self._resolve_collection_slug(session, fallback_hint=fallback_hint)
            collection_dir = self.public_root / slug
            collection_dir.mkdir(parents=True, exist_ok=True)

            # Ensure all visual diagram parts for this session exist inside collection_dir
            updated_nodes: dict[str, ExplorationNode] = {}
            copied_any = False
            for nid, node in session.nodes.items():
                src = Path(node.diagram_meta.artifact_path)
                dst = collection_dir / node.diagram_meta.filename
                if src.is_file() and src.resolve() != dst.resolve():
                    atomic_write_bytes(dst, src.read_bytes(), mode=0o644)
                    copied_any = True
                if dst.is_file() and str(dst) != node.diagram_meta.artifact_path:
                    updated_meta = node.diagram_meta.model_copy(
                        update={"artifact_path": str(dst)}
                    )
                    updated_nodes[nid] = node.model_copy(update={"diagram_meta": updated_meta})
                else:
                    updated_nodes[nid] = node

            public_session = (
                session.model_copy(update={"nodes": updated_nodes})
                if copied_any or updated_nodes != session.nodes
                else session
            )
            if (
                effective_out_dir is None
                or effective_out_dir.resolve() != collection_dir.resolve()
                or copied_any
            ):
                pub_doc_path = self.store.write_session_document(
                    public_session,
                    out_dir=collection_dir,
                    offline_html=self.offline_html,
                )
                if self.out_dir is None:
                    doc_path = pub_doc_path

            entries = entries_from_session(public_session, base_dir=collection_dir.resolve())
            summary = build_collection_summary(
                slug=slug,
                entries=entries,
                domain=(
                    session.thematic_envelope.domain
                    if session.thematic_envelope is not None
                    else None
                ),
            )
            pub_index_path, _ = rebuild_public_root_index(
                self.public_root,
                override_summaries={slug: summary},
                offline_html=self.offline_html,
            )

        self.last_document_path = doc_path
        self.last_public_index_path = pub_index_path
        return doc_path, pub_index_path

    @staticmethod
    def _require_cursor_node(session: ExplorationSession) -> ExplorationNode:
        if session.cursor_node_id is None or session.cursor_node_id not in session.nodes:
            raise BoomDrillError(
                f"Session {session.session_id} has no active cursor node. Start a root first."
            )
        return session.nodes[session.cursor_node_id]

    def _restore_state_after_error(self, session: ExplorationSession) -> None:
        if session.cursor_node_id is not None:
            session.state = SessionState.AWAIT_NEXT_ACTION
        else:
            session.state = SessionState.IDLE
        session.updated_at = datetime.now(UTC)
        self.store.save(session)

    @staticmethod
    def _update_thematic_envelope(
        *,
        session: ExplorationSession,
        response_envelope: ThematicEnvelope,
        seed_expansion: SeedExpansion | None,
    ) -> None:
        if session.thematic_envelope is None:
            seed_word = (
                seed_expansion.seed_word
                if seed_expansion is not None
                else response_envelope.seed_word
            )
            session.thematic_envelope = response_envelope.model_copy(
                update={"seed_word": seed_word}
            )
            return

        merged_constructs = list(session.thematic_envelope.key_constructs)
        seen = {c.lower() for c in merged_constructs}
        for construct in response_envelope.key_constructs:
            if construct.lower() not in seen:
                merged_constructs.append(construct)
                seen.add(construct.lower())
        session.thematic_envelope = session.thematic_envelope.model_copy(
            update={"key_constructs": merged_constructs[:24]}
        )

    @staticmethod
    def _choose_corpus_root(
        parsed_by_id: dict[str, ParsedArtifact],
        explicit_root_id: str | None,
    ) -> str:
        if explicit_root_id is not None:
            if explicit_root_id not in parsed_by_id:
                raise BoomDrillError(
                    f"Requested root_node_id {explicit_root_id!r} not found in corpus "
                    f"(found: {', '.join(sorted(parsed_by_id))})."
                )
            return explicit_root_id

        if ROOT_CORPUS_ID in parsed_by_id:
            return ROOT_CORPUS_ID

        # Heuristic: prefer weighted_causal_dag or answer covering most sibling prompts
        best_id = sorted(parsed_by_id)[0]
        best_score = -1.0
        for nid, art in parsed_by_id.items():
            ans_tokens = tokenize_text(art.answer_markdown)
            score = 0.0
            if art.topology == DiagramTopology.WEIGHTED_CAUSAL_DAG:
                score += 1.5
            for other_id, other in parsed_by_id.items():
                if other_id == nid:
                    continue
                other_tokens = tokenize_text(other.prompt)
                if other_tokens:
                    score += len(ans_tokens & other_tokens) / len(other_tokens)
            if score > best_score:
                best_score = score
                best_id = nid
        return best_id

    @staticmethod
    def _build_corpus_envelope(
        root_id: str,
        root_parsed: ParsedArtifact,
    ) -> ThematicEnvelope:
        if root_id == ROOT_CORPUS_ID:
            return PSYCHOLOGY_ENVELOPE
        constructs = root_parsed.answer_anatomy.mechanism_headings[:8]
        return ThematicEnvelope(
            domain=root_parsed.title,
            core_phenomenon=root_parsed.prompt,
            key_constructs=constructs,
            seed_word=None,
        )

    @staticmethod
    def _extract_corpus_anchors(parsed: ParsedArtifact) -> list[CausalAnchor]:
        known = psychology_anchors_for_node(parsed.node_id)
        if known:
            return known
        anchors: list[CausalAnchor] = []
        seen: set[str] = set()
        for idx, heading in enumerate(parsed.answer_anatomy.mechanism_headings[:8], start=1):
            slug = re.sub(r"[^a-z0-9]+", "_", heading.lower()).strip("_")[:60]
            if len(slug) < 2:
                slug = f"heading_{idx}"
            if slug in seen:
                slug = f"{slug}_{idx}"
            seen.add(slug)
            anchors.append(
                CausalAnchor(
                    anchor_id=slug,
                    label=heading,
                    kind="mechanism",
                    summary=f"Extracted mechanism heading from {parsed.title}.",
                )
            )
        return anchors

    @staticmethod
    def _make_imported_node(
        *,
        parsed: ParsedArtifact,
        source_path: Path,
        parent_id: str | None,
        depth: int,
        anchors: list[CausalAnchor],
        created_at: datetime,
    ) -> ExplorationNode:
        diagram_meta = DiagramArtifactMeta(
            node_id=parsed.node_id,
            filename=parsed.filename,
            artifact_path=str(source_path),
            sha256=parsed.sha256,
            flavor=parsed.flavor,
            title=parsed.title,
            topology=parsed.topology,
            viewbox=parsed.viewbox,
            control_labels=parsed.control_labels,
            state_key="viz.state",
            byte_size=parsed.byte_size,
        )
        return ExplorationNode(
            node_id=parsed.node_id,
            parent_id=parent_id,
            depth=depth,
            input_kind=InputKind.IMPORTED_CORPUS,
            raw_user_input=parsed.prompt,
            canonical_prompt=parsed.prompt,
            answer_markdown=parsed.answer_markdown,
            answer_anatomy=parsed.answer_anatomy,
            diagram_meta=diagram_meta,
            extracted_anchors=anchors,
            followups=[],
            created_at=created_at,
        )

    @staticmethod
    def _infer_corpus_edge(
        *,
        root_anchors: list[CausalAnchor],
        child_parsed: ParsedArtifact,
    ) -> tuple[FollowUpOperator, list[str], str]:
        if child_parsed.node_id == FATHER_TRIAD_ID:
            return (
                FollowUpOperator.MODERATOR_EXPANSION,
                ["paternal_care_buffer", "absent_passive_father", "maternal_enmeshment"],
                (
                    "Promotes the root's paternal care buffer and absent-father vacuum caveats "
                    "into an orthogonal Mother x Father systemic triad."
                ),
            )
        if child_parsed.node_id == BIFURCATION_ID:
            return (
                FollowUpOperator.PHENOTYPE_BIFURCATION,
                ["grandiose_vs_vulnerable", "romantic_workplace_arenas"],
                (
                    "Promotes the root's grandiose vs. vulnerable adult masks across dating and "
                    "workplace arenas into a dual-branch ego-threat bifurcation diagram."
                ),
            )

        op = {
            DiagramTopology.SYSTEMIC_INTERACTION_TRIAD: FollowUpOperator.MODERATOR_EXPANSION,
            DiagramTopology.DUAL_BRANCH_BIFURCATION: FollowUpOperator.PHENOTYPE_BIFURCATION,
            DiagramTopology.FEEDBACK_LOOP_STATE_MACHINE: FollowUpOperator.MEDIATOR_MICRO_ZOOM,
        }.get(child_parsed.topology, FollowUpOperator.COMPARATIVE_INTERVENTION)
        matched = [a.anchor_id for a in root_anchors[:2]]
        return (
            op,
            matched,
            f"Imported corpus drill-down into {child_parsed.title}.",
        )
