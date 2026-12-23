# Framework architecture: boom-drill

`boom-drill` is a Linux-only Python 3.11+ programming framework and CLI (`boom` and `boom-drill`) that guides a user from a single seed word or domain prompt into a branching exploration graph using a two-tier HTML output model. Tier 1 emits self-contained interactive visual diagram parts (`interactive_visual_im_<16hex>.html`) preserving the dual-comment contract (`<!-- Prompt: ... -->` and `<!-- Answer: ... -->`) established by the reference diagram part outputs in [`../psychology/`](../psychology/) and analyzed in [`corpus-analysis.md`](./corpus-analysis.md). Tier 2 compiles those diagram parts into standalone 4-section visual HTML documents (`index.html` or `--out <file>.html`) and an optional static web root portal under [`../public/`](../public/). Inference runs on Gemini 4 Neon at `XHIGH` thinking effort, ranks two to three high-specificity follow-up suggestions per step, and filters custom follow-up prompts through a hybrid thematic coherence gate.

## Exploration DAG and node algebra

An exploration session is defined as a 5-tuple:

$$\mathcal{S} = (s_{\text{id}}, \tau, G, c, \theta)$$

Here $s_{\text{id}} \in \{0\text{--}9, a\text{--}f\}^{16}$ is the 16-character lowercase hex session identifier, $\tau = (\text{domain}, \text{core\_phenomenon}, \text{key\_constructs}, \text{seed\_word})$ is the thematic envelope anchored at root creation, $G = (V, E)$ is a rooted directed acyclic graph (specifically an exploration tree with typed drill-down edges), $c \in V \cup \{\bot\}$ is the active cursor node (`None` only prior to root creation), and $\theta$ holds the active runtime configuration (backend driver, thinking level `xhigh`, offline HTML setting, and coherence thresholds).

Each exploration node $v \in V$ (`ExplorationNode` in `boom_drill.models.domain`) carries:

* Identity and lineage metadata: `node_id` (16 lowercase hex chars matching `interactive_visual_im_<16hex>.html`), `parent_id` (`None` iff `depth == 0`), `depth`, `input_kind` (`single_word_seed`, `root_prompt`, `suggested_followup`, `custom_followup`, or `imported_corpus`), `raw_user_input`, and `canonical_prompt` (stored verbatim in `<!-- Prompt: ... -->`).
* Decision provenance: `seed_expansion` (`SeedExpansion`, set only when `input_kind == "single_word_seed"`) and `relation_decision` (`RelationDecision`, set only when `input_kind == "custom_followup"`).
* Content and artifact metadata: `answer_markdown` (stored verbatim in `<!-- Answer: ... -->`), `answer_anatomy` (`AnswerAnatomy`), and `diagram_meta` (`DiagramArtifactMeta` tracking `filename`, `artifact_path`, `sha256`, `flavor`, `title`, `topology`, `viewbox`, `control_labels`, `state_key = "viz.state"`, and `byte_size`).
* Causal graph hooks: `extracted_anchors` (list of typed `CausalAnchor` items with `kind` in `{"pathway", "mediator", "outcome", "moderator", "caveat", "arena", "mechanism"}`), `followups` (strictly 2 to 3 ranked `FollowUpSuggestion` items for all non-imported nodes), `rejected_attempts` (audit log of custom prompts rejected while the cursor stood at $v$), and `usage` (`TokenUsage`).

Each directed edge $e = (u \to v) \in E$ (`ExplorationEdge`) stores `source_id`, `target_id`, `operator` (`FollowUpOperator`), `matched_anchor_ids` (a non-empty subset of anchors in the ancestor chain), `bridge_statement` (concise causal link explaining how $v$ extends $u$), and `coherence_score` (`1.0` for curated suggestions or $S \in [0, 1]$ for accepted custom prompts).

For any cursor node $u \in V$, the ancestor chain and cumulative anchor set are:

$$\mathcal{A}(u) = [v_0, v_1, \dots, u], \quad \text{Anchors}(\mathcal{A}(u)) = \bigcup_{w \in \mathcal{A}(u)} w.\text{extracted\_anchors}$$

Backtracking sets $c \leftarrow w$ for any $w \in V$, supporting sibling branches from the same parent node just as [`interactive_visual_im_aaf30a58e9e55b7c.html`](../psychology/interactive_visual_im_aaf30a58e9e55b7c.html) branches into [`interactive_visual_im_c6a462a14546fbbd.html`](../psychology/interactive_visual_im_c6a462a14546fbbd.html) and [`interactive_visual_im_357e7709832db0ea.html`](../psychology/interactive_visual_im_357e7709832db0ea.html). Rejected custom follow-ups append a `RejectedAttempt` to `u.rejected_attempts` and never enter $V$ or move $c$.

## Twelve-state execution FSM

`DrillDownEngine` executes sessions across twelve explicit states (`SessionState`).

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> INGEST_INPUT : start raw_input
    IDLE --> AWAIT_NEXT_ACTION : resume session or import_corpus

    INGEST_INPUT --> EXPAND_SINGLE_WORD_SEED : single-word seed at root
    INGEST_INPUT --> GENERATE_ARTIFACT : root_prompt or suggested_followup
    INGEST_INPUT --> EVALUATE_RELATION_GATE : custom_followup with active cursor

    EXPAND_SINGLE_WORD_SEED --> GENERATE_ARTIFACT : select framing 1..3 or auto_expand
    EXPAND_SINGLE_WORD_SEED --> INGEST_INPUT : user enters custom root framing
    EXPAND_SINGLE_WORD_SEED --> TERMINATED : cancel or SIGINT

    EVALUATE_RELATION_GATE --> GENERATE_ARTIFACT : ACCEPT_DIRECT
    EVALUATE_RELATION_GATE --> SYNTHESIZE_BRIDGE : ACCEPT_BRIDGED
    EVALUATE_RELATION_GATE --> REJECTION_FEEDBACK : REJECT

    SYNTHESIZE_BRIDGE --> GENERATE_ARTIFACT : bind bridge_statement to request

    REJECTION_FEEDBACK --> AWAIT_NEXT_ACTION : log RejectedAttempt and keep cursor

    GENERATE_ARTIFACT --> VALIDATE_AND_PACK_ARTIFACT : structured payload received
    GENERATE_ARTIFACT --> AWAIT_NEXT_ACTION : backend error with intact cursor

    VALIDATE_AND_PACK_ARTIFACT --> GENERATE_ARTIFACT : portable_v1 error and retries under limit
    VALIDATE_AND_PACK_ARTIFACT --> PRESENT_AND_PREVIEW : valid HTML saved and cursor updated

    PRESENT_AND_PREVIEW --> AWAIT_NEXT_ACTION : interactive drill loop continues
    PRESENT_AND_PREVIEW --> TERMINATED : single-shot ask or max_depth reached

    AWAIT_NEXT_ACTION --> INGEST_INPUT : select suggestion 1..k or custom c
    AWAIT_NEXT_ACTION --> BACKTRACK_CURSOR : select tree or backtrack to node w
    AWAIT_NEXT_ACTION --> PRESENT_AND_PREVIEW : select preview p
    AWAIT_NEXT_ACTION --> TERMINATED : quit q, EOF, or SIGINT

    BACKTRACK_CURSOR --> AWAIT_NEXT_ACTION : cursor set to w
    TERMINATED --> [*]
```

Three state invariants keep the DAG consistent across failures:

* The cursor $c$ advances only after `VALIDATE_AND_PACK_ARTIFACT` passes every error-level check, writes the visual diagram part (`interactive_visual_im_<16hex>.html`) and session JSON atomically, and compiles/refreshes the session's 4-section visual HTML document (`index.html`, plus `<public_root>/index.html` when `--public-root` or `--collection` is active), populating `DrillStepResult.document_path` and `DrillStepResult.public_index_path`.
* Backend errors during `GENERATE_ARTIFACT` return to `AWAIT_NEXT_ACTION` with the prior cursor intact whenever a root node already exists.
* Rejected custom prompts route through `REJECTION_FEEDBACK` back to `AWAIT_NEXT_ACTION` without mutating $V$, $E$, or $c$.

## Single-word seed expansion protocol

Starting a diagram directly from one bare word (such as `"narcissism"`, `"enmeshment"`, `"apoptosis"`, or `"stagflation"`) produces broad encyclopedic overviews rather than interacting causal variables. When the session has no root (`cursor is None`), `is_single_word_seed(raw: str) -> bool` detects bare seed inputs before generation.

The predicate strips leading/trailing whitespace and surrounding quotes, rejects inputs containing internal whitespace, and matches `r"[A-Za-z][A-Za-z0-9'\-]{1,48}"` (so hyphenated or apostrophized terms such as `"self-efficacy"` and `"father-hunger"` qualify). At `depth >= 0`, single-word custom follow-ups skip seed expansion and pass through `RelationGate`, which either rejects them as under-specified with concrete rewrites or accepts them with an explicit causal bridge when they target a parent anchor.

When triggered at root, `backend.expand_seed` invokes Gemini 4 Neon (`XHIGH`) with a strict `SeedExpandResponse` schema returning three `SeedCandidate` framings. Each candidate specifies `rank` (`1..3`), `domain`, `angle_title`, `canonical_prompt` (a causal inquiry matching the specificity of the root prompt in `../psychology/`), `interacting_variables` (2 to 8 named variables), `recommended_topology`, and `rationale`.

In interactive TTY mode, the CLI presents options `[1]..[3]` plus `[c]` to write a custom root framing. In non-interactive or `--auto-expand` mode, the engine selects rank 1 deterministically. In all cases, `<!-- Prompt: ... -->` receives the expanded `canonical_prompt` verbatim rather than the bare seed word, while `node.raw_user_input` and `node.seed_expansion` retain full provenance in the session record.

## Dual-comment and Portable Luminous HTML contract

### Comment header grammar, sanitization, and five-movement prose

Every artifact uses the filename grammar `interactive_visual_im_<16hex>.html` (`secrets.token_hex(8)` for live runs, truncated SHA-256 for deterministic runs, and verbatim preservation when importing corpus files). `boom_drill.corpus.parser` parses both legacy and `portable_v1` files with:

```python
HEADER_RE = re.compile(
    r"^\ufeff?\s*<!--\s*Prompt:\s*\r?\n?(.*?)\s*-->\s*<!--\s*Answer:\s*\r?\n?(.*?)\s*-->",
    re.DOTALL,
)
```

Before serialization, `sanitize_comment_body(text)` replaces literal `-->` with `→` (U+2192) and `--!>` with `—!>` (U+2014 + `!>`), strips any leading `>` or `->` at index 0, and verifies that no `--!?>` closing sequence survives while preserving Markdown `---` rules and table dividers. `clean_citation_artifacts(text)` strips malformed web-export punctuation remnants (`` `, ` ``, `` `` ``, `,.`) without disturbing valid inline code spans.

Every generated `<!-- Answer: ... -->` follows the five-movement structure observed in [`corpus-analysis.md`](./corpus-analysis.md): a concrete second-person opening vignette with a core reframe, categorized mechanism headings (`##`/`###`) with named metaphors and empirical/theoretical constructs, a conceptual synthesis or boundary-calibration section that seeds forward hooks, a `---`-delimited diagram introduction sentence naming the controls, and a second `---`-delimited guided interaction callout citing exact bolded UI control labels from the widget DOM.

### Portable Luminous Runtime (`portable_v1`)

`boom_drill.html.runtime` and `boom_drill.html.packer` replace the ~154.5 KB of legacy host boilerplate with a ~12 KB HTML5-valid runtime:

* Valid `<head>` CSP: emits `<meta http-equiv="Content-Security-Policy">` inside `<head>` (never before `<html>`). The default policy locks execution to `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src data: https://fonts.gstatic.com; img-src data: blob:; form-action 'none'; base-uri 'none'; object-src 'none'; child-src 'none'; frame-src 'none'; worker-src 'none'`. Passing `--offline-html` drops both Google Fonts hosts and falls back to Linux system sans and monospace stacks.
* Token and component stylesheet (`<style id="boom-lumi-tokens">`): ships the exact Luminous CSS custom properties (light and dark values remapped on `:root[data-theme="dark"]` and `@media (prefers-color-scheme: dark)` with `color-scheme`, `@media (forced-colors: active)`, and `svg text { stroke: none; paint-order: fill; }`) plus the 13 `.lumi-*` typography and control classes.
* Dual standalone and embedded layout: an inline boot check toggles `document.documentElement.classList.toggle('is-embedded', window.self !== window.top)`. Standalone views (`html:not(.is-embedded)`) set `overflow-y: auto`, `background: var(--surface)`, `padding: 24px 16px`, and `.widget-container { max-width: 708px; margin: 0 auto; }`, fixing the scroll-clipping and washout bugs of raw legacy exports. Embedded views (`html.is-embedded`) switch to transparent `overflow-y: hidden` and run a `ResizeObserver` posting `{ type: 'widget-resize', height }` to `window.parent`.
* Slim runtime scripts (~4.3 KB total): `boom-theme-init` (~0.8 KB) syncs OS theme and `APPLY_THEME` / `set-theme` messages; `boom-page-vault` (~1.5 KB) exposes the frozen `window.pageVault` API (`ready`, `load`, `save`, `remove`, `keys`, `onRestore`, `MAX_BYTES = 65536`, trusted-user-input write gate) backed by namespaced `localStorage` (`boom:viz:<node_id>:<key>`) when standalone and `WIDGET_STATE_UPDATE` / `RESTORE_STATE` `postMessage` when embedded; `boom-a11y-helper` (~1.5 KB) provides `#lumi-chart-live` (`role="status" aria-live="polite"`) and fallback Arrow/Home/End roving-tabindex navigation; and a conditional slider normalizer (~0.5 KB) is injected only when the bespoke HTML contains `type="range"`.

Bespoke diagrams use pure inline HTML, CSS, SVG, and vanilla ES6 JavaScript across four canonical topologies (`DiagramTopology`):

* `weighted_causal_dag` (`viewBox="0 0 680 468"`): 3-stage weighted flow DAG with toggleable drivers, presets, animated primary cubic Bezier edges (`prefers-reduced-motion` guarded), 1-hop hover isolation, and clickable node cards.
* `systemic_interaction_triad` (`viewBox="0 0 660 348"`): 2-axis exclusive selector matrix ($X \times Y$) driving a 3-node systemic triangle with clickable enclosed midpoint edge pills, semantic edge colors, and four animated CSS percentage meters.
* `dual_branch_bifurcation` (`viewBox="0 0 680 676"`): segmented arena tablist and trigger chip strip routing a shared central diamond into two symmetrical 4-stage columns with stage-pair contrast inspection.
* `feedback_loop_state_machine` (`viewBox="0 0 680 480"`): cyclic state-transition or developmental phase loop with clickable phase nodes, transition trigger toggles, and escalation/dampening loop indicators suited to `mediator_micro_zoom` explorations.

### Static `ArtifactValidator` checks and repair loop

Before saving any `portable_v1` artifact (and during `boom inspect`), `boom_drill.html.validator` runs 13 static checks.

| Check ID | Scope | Severity (`portable_v1` / `legacy_luminous`) | Rule |
| :--- | :--- | :--- | :--- |
| `HDR_PARSE` | Both | `error` / `error` | Leading `<!-- Prompt: ... -->` and `<!-- Answer: ... -->` parse cleanly before `<!DOCTYPE html>`. |
| `HDR_COMMENT_SAFE` | Both | `error` / `warning` | Zero raw `-->` or `--!>` inside Prompt or Answer bodies. |
| `HDR_CITATIONS_CLEAN` | Both | `error` / `warning` | Zero stray grounding artifacts (`` `, ` ``, `` `` ``, `,.`) in Answer. |
| `ANS_FIVE_MOVEMENTS` | `portable_v1` | `warning` / `info` | Non-empty opening vignette, at least 2 Markdown headings (`##`/`###`), and `---` diagram intro delimiter. |
| `ANS_UI_LABEL_MATCH` | `portable_v1` | `warning` / `info` | Bold UI control references in Movement 5 match widget button, chip, or tab labels. |
| `HTML_VALID_CSP_HEAD` | `portable_v1` | `error` / `info` | `<meta http-equiv="Content-Security-Policy">` appears inside `<head>` with `default-src 'none'` and zero CDN script hosts. |
| `SEC_NO_EXTERNAL_JS` | Both | `error` / `error` | Zero `<script src=...>` tags and zero external `https://` `<link rel="stylesheet">` tags. |
| `SEC_NO_UNSAFE_DOM` | `portable_v1` | `error` / `warning` | Zero occurrences of `.innerHTML`, `.outerHTML`, `insertAdjacentHTML`, `document.write`, `eval(`, or `new Function` in bespoke `<script>`. |
| `SVG_PRESENT_AND_VIEWBOX` | Both | `error` / `error` | At least one inline `<svg>` with an integer `viewBox="0 0 W H"`. |
| `SVG_TOKEN_COLORS` | `portable_v1` | `error` / `info` | Zero hardcoded `#rgb` or `#rrggbb` hex fills or strokes inside `<svg>...</svg>` (must use `var(--...)`, `none`, `transparent`, or `currentColor`). |
| `UI_WIDGET_CONTAINER` | Both | `error` / `error` | Contains `.widget-container`, at least 2 interactive controls (`<button>` or `role="button"|"tab"|"radio"`), and an `aria-live="polite"` region. |
| `STATE_PAGE_VAULT` | `portable_v1` | `error` / `info` | Bespoke JS references `pageVault` and canonical state key `'viz.state'` (or `"viz.state"`). |
| `A11Y_REDUCED_MOTION` | `portable_v1` | `warning` / `info` | Any bespoke `<style>` defining `@keyframes` also defines a `prefers-reduced-motion` rule. |

When `portable_v1` validation reports one or more `error` issues, `DrillDownEngine` runs up to one automatic repair pass (`max_repair_attempts=1`), sending the exact `ValidationIssue` list back to Gemini 4 Neon (`XHIGH`) in `GenerateNodeRequest.repair_feedback`. If the repaired artifact still fails an error check, the engine raises `ArtifactValidationError` and writes nothing to disk.

## Compiled visual HTML documents and public web root

`boom-drill` separates individual diagram modules from compiled multi-topic reader publications and isolates published static websites inside a dedicated web server root directory.

### Two-tier HTML output model

* Tier 1 visual diagram parts (`interactive_visual_im_<16hex>.html`) are standalone interactive HTML/SVG modules prefixed with `<!-- Prompt: ... -->` and `<!-- Answer: ... -->`. Newly generated outputs use the ~12 KB `portable_v1` Luminous runtime, while the three unmodified files in [`../psychology/`](../psychology/) (`legacy_luminous` flavor) remain read-only reference diagram part outputs in Git.
* Tier 2 compiled visual HTML documents (`index.html` or `--out <file>.html`) are standalone HTML5 documents (`<html lang="en" data-boom-doc="visual_v1">`) compiled by `boom_drill.html.document` (re-exported from `boom_drill.html`). Every document renders four numbered visual sections in static HTML (readable with zero JavaScript) and adds client-side view switching (`All 4 Sections` and `Focused Section`), per-topic filter chips, and light/dark theme controls:
  1. `1. Topics of the Prompts` (`#section-topics`, `data-section="topics"`): visual topic atlas and exploration lineage tree displaying parent-child branch connectors, depth, topology, causal operator, bridge indicator, and direct jump links to each topic's prompt, answer, and diagram.
  2. `2. Prompts` (`#section-prompts`, `data-section="prompts"`): structured prompt cards displaying each prompt verbatim alongside seed-word provenance and causal bridge context linking follow-ups to their parent topic.
  3. `3. Answers` (`#section-answers`, `data-section="answers"`): citation-cleaned Markdown from `<!-- Answer: ... -->` rendered via `MarkdownIt("commonmark", {"html": False}).enable("table")` (`clean_citation_artifacts` applied first), presenting opening vignettes, mechanism headings, responsive tables, diagram bridge introductions, guided callouts, and follow-up suggestions.
  4. `4. Diagrams` (`#section-diagrams`, `data-section="diagrams"`): framed `<iframe class="diagram-frame">` cards embedding each visual diagram part in `linked` mode (relative `./interactive_visual_im_*.html` when co-located or exact POSIX `os.path.relpath`, plus a direct standalone link) or `srcdoc` mode (single self-contained HTML file with `html.escape(..., quote=True)` `srcdoc` attributes).

### Document compiler API, iframe interop, and CSP

`boom_drill.html.document` (re-exported by `boom_drill.html`) exposes two Pydantic v2 models (`ConfigDict(extra="forbid")`) and seven functions:

* `TopicEntry`: normalized per-node record (`node_id`, `parent_id`, `depth`, `topic`, `domain`, `prompt`, `answer_markdown`, `answer_anatomy`, `diagram_filename`, `diagram_title`, `topology`, `flavor`, `operator`, `bridge_statement`, `followups`, `diagram_rel_href`, `diagram_raw_html`).
* `CollectionSummary`: portal catalog card (`slug`, `title`, `domain`, `href`, `topics`, `prompt_count`, `diagram_count`, `root_prompt`).
* `derive_topic_label(prompt, diagram_title, anatomy) -> str`: derives a clean topic heading from the diagram title, prompt focus, or answer headings without truncated raw noise.
* `entries_from_session(session, *, base_dir=None, load_raw_html=False) -> list[TopicEntry]`: traverses the exploration DAG in tree order from root and resolves relative `diagram_rel_href` paths (or loads raw HTML for `srcdoc`).
* `entries_from_artifacts(artifacts, *, base_dir=None, root_node_id=None) -> list[TopicEntry]`: orders parsed diagram part files from a directory (such as [`../psychology/`](../psychology/)) into a rooted hierarchy with inferred follow-up operators.
* `render_visual_document(entries, *, title=None, domain=None, seed_word=None, embed_mode="linked", offline_html=False) -> str`, `render_session_document(...) -> str`, and `render_artifacts_document(...) -> str`: render the 4-section visual HTML document.
* `render_public_root_index(collections, *, site_title="HTML Boom — Visual Explorations", base_url=None, offline_html=False) -> str`: renders the static public root portal (`public/index.html`) with client-side collection filtering.

Theme sync, iframe sizing, and security follow four rules across both `legacy_luminous` ([`../psychology/`](../psychology/)) and `portable_v1` diagram parts:

* The document runtime listens for `widget-resize` `postMessage` events matched per iframe (`event.source === iframe.contentWindow`), updates each frame's height dynamically, and runs a fallback sizing sync on load.
* On initial load and theme toggle, the document broadcasts both `{ type: 'APPLY_THEME', theme }` and `{ type: 'set-theme', theme }` to every `.diagram-frame`, matching the theme listeners in both `psychology/` and `portable_v1` diagram parts.
* All inline scripts use `.textContent`, `classList`, and `dataset` with zero `.innerHTML` calls and zero external JavaScript libraries. User-visible strings and `srcdoc` attributes are escaped with `html.escape(..., quote=True)`, and Answer Markdown disables raw HTML (`html: False`).
* Compiled visual documents emit `<meta http-equiv="Content-Security-Policy">` with `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src data: https://fonts.gstatic.com; img-src data: blob:; frame-src 'self' about: blob:; child-src 'self' about: blob:; form-action 'none'; base-uri 'none'; object-src 'none'`. The public root portal tightens this to `frame-src 'none'` and `img-src data:`. Passing `offline_html=True` (`--offline-html`) removes both Google Fonts hosts on both document types.

### Automatic compilation, `boom publish`, and `public/` web root

`SessionStore.document_path(...)` and `SessionStore.write_session_document(...)` compile and atomically write `index.html` alongside diagram parts on every `DrillDownEngine` generation step (`start_root`, `confirm_seed_selection`, `select_followup`, `submit_custom_followup`) and on `import_corpus_session(...)`. `DrillDownEngine` accepts optional `public_root` and `collection_slug` parameters and records the written paths on `DrillStepResult.document_path` and `DrillStepResult.public_index_path` (plus `engine.last_document_path` and `engine.last_public_index_path`).

`boom publish TARGET` compiles any diagram-parts directory, single visual diagram part `.html` file, or saved 16-hex session ID on demand, enforcing a hard guard that refuses to overwrite any `interactive_visual_im_*.html` file or input diagram source:

```bash
# Publish psychology/ diagram parts into the repository public/ web root
boom publish psychology/ --public-root public --collection psychology

# Publish a portable linked site (index.html + copied visual diagram parts)
boom publish psychology/ --out /tmp/psychology-site/index.html --copy-diagrams

# Publish a single self-contained HTML bundle embedding diagrams via srcdoc
boom publish psychology/ --out /tmp/psychology-bundle.html --embed srcdoc
```

The repository defines [`../public/`](../public/) as its web server public root (`DEFAULT_PUBLIC_ROOT = Path("public")` in `boom_drill.session.store`, overridable with `--public-root PATH` or `BOOM_PUBLIC_ROOT`). Collection slugs are validated against `^[a-z0-9][a-z0-9_-]{0,63}$` (`validate_collection_slug`, `sanitize_collection_slug`, `resolve_public_root`). Whenever a collection is published into `--public-root`, `boom-drill` writes `<public_root>/<slug>/index.html`, copies linked visual diagram parts into `<public_root>/<slug>/` (defaulting `--copy-diagrams` to `True` in `linked` mode), and atomically rebuilds `<public_root>/index.html` via `build_collection_summary`, `scan_public_collections`, and `rebuild_public_root_index`.

```text
public/                                              # Web server document root (isolated from src/, tests/, docs/, .git/)
├── index.html                                       # Root portal built by render_public_root_index()
└── <collection>/                                    # e.g. public/psychology/
    ├── index.html                                   # Compiled 4-section visual HTML document
    └── interactive_visual_im_<16hex>.html           # Linked visual diagram parts output by boom-drill
```

Pointing `nginx` (`root /path/to/boom/public;`), `caddy` (`root * /path/to/boom/public`), or `python3 -m http.server 8000 -d public` at `public/` serves `/`, `/<collection>/`, `/<collection>/index.html`, and `/<collection>/interactive_visual_im_<16hex>.html` directly while keeping `src/`, `tests/`, `docs/`, `pyproject.toml`, and `.git/` outside the web root.

## Follow-up suggestion ranking and cardinality contract

Every non-imported `ExplorationNode` enforces `2 <= len(followups) <= 3` at the Pydantic model layer (`_enforce_followup_cardinality`), targeting 3 suggestions and always displaying custom prompt option `[c]` alongside them. Suggestions span the four `FollowUpOperator` categories: `moderator_expansion`, `phenotype_bifurcation`, `mediator_micro_zoom`, and `comparative_intervention`.

During generation, the backend proposes 2 to 5 candidate `FollowUpSuggestion` items, each naming its `operator`, `anchor_ids`, `target_topology`, `title`, `prompt`, `rationale`, and three LLM-assessed scores in `[0.0, 1.0]`: `specific_domain_value` ($V_{\text{domain}}$), `causal_anchor_strength` ($A_{\text{anchor}}$), and `diagram_suitability` ($D_{\text{diagram}}$). `boom_drill.engine.followup_ranker` then runs deterministic scoring and selection in Python:

1. Verify every candidate's `anchor_ids` against `node.extracted_anchors`; multiply $A_{\text{anchor}}$ by `0.5` if none of the cited anchor IDs exist on the parent node.
2. Compute novelty deterministically against all prompts already visited in $V$:
   $$N_{\text{novelty}}(s) = 1 - \max_{w \in V} \text{Jaccard}_{\text{tokens}}(s.\text{prompt}, w.\text{canonical\_prompt})$$
3. Prune near-duplicates where $\max_{w \in V} \text{Jaccard}_{\text{tokens}} > 0.72$.
4. Compute the composite ranking score:
   $$R(s) = 0.35\,V_{\text{domain}}(s) + 0.30\,A_{\text{anchor}}(s) + 0.20\,D_{\text{diagram}}(s) + 0.15\,N_{\text{novelty}}(s)$$
5. Sort descending by $R(s)$ and greedily pick up to `target_count` (default `3`, bounded to `[2, 3]`) enforcing unique `operator` values across selected suggestions. If fewer than 2 items survive operator-uniqueness filtering, relax the uniqueness constraint across remaining non-duplicate candidates. If fewer than 2 candidates remain overall, raise `FollowUpCardinalityError`.

## Hybrid thematic coherence and relation gate

When a user selects `[c]` and submits a custom prompt $P_{\text{next}}$ at cursor $u$, `boom_drill.engine.relation_gate.RelationGate` evaluates whether $P_{\text{next}}$ connects causally to the ancestor chain $\mathcal{A}(u)$ or must be rejected.

```mermaid
sequenceDiagram
    participant User
    participant Engine as DrillDownEngine
    participant Gate as RelationGate
    participant Neon as NeonBackend
    participant Pack as Packer and ArtifactValidator

    User->>Engine: submit_custom_followup(P_next)
    Engine->>Gate: evaluate(session, P_next)
    Gate->>Gate: Stage 0 checks (length >= 4, ancestor Jaccard < 0.90)
    alt Stage 0 fails
        Gate-->>Engine: REJECT (INVALID_INPUT or DUPLICATE_OF_ANCESTOR)
        Engine-->>User: Rejection scorecard + 2-3 reformulations (cursor unchanged)
    else Stage 0 passes
        Gate->>Neon: evaluate_relation(P_next, envelope, ancestors)
        Neon-->>Gate: RelationGateResponse (C1..C4, anchor_ids, operator, bridge)
        Gate->>Gate: Intersect anchor_ids, enforce hard veto floors, compute S
        alt Veto floor failed or S < 0.60
            Gate-->>Engine: REJECT + RelationRejection
            Engine-->>User: Rejection scorecard + 2-3 reformulations (cursor unchanged)
        else ACCEPT_DIRECT or ACCEPT_BRIDGED
            Gate-->>Engine: RelationDecision (with bridge_statement if bridged)
            Engine->>Neon: generate_node(prompt, ancestors, bridge_statement)
            Neon-->>Engine: GenerateNodeResponse
            Engine->>Pack: pack_portable_artifact + validate_artifact_html
            Pack-->>Engine: Valid HTML (after <= 1 repair pass if needed)
            Engine-->>User: Saved artifact, updated cursor, and 2-3 ranked follow-ups
        end
    end
```

### Stage 0 deterministic pre-checks

Before making any model call, `RelationGate` runs two local checks:

* Inputs shorter than 4 stripped characters or containing only punctuation fail immediately with `REJECT` (`INVALID_INPUT`).
* Inputs with token-Jaccard similarity $\ge 0.90$ against any $w \in \mathcal{A}(u)$ fail immediately with `REJECT` (`DUPLICATE_OF_ANCESTOR`), advising the user to backtrack to `w.node_id` or narrow onto a specific sub-mechanism.

### Stage 1 four-factor rubric and hard veto floors

Inputs that pass Stage 0 are evaluated by Gemini 4 Neon (`XHIGH`) against the thematic envelope $\tau$, the ancestor chain $\mathcal{A}(u)$, and $\text{Anchors}(\mathcal{A}(u))$ under a structured `RelationGateResponse` schema.

| Factor | Field name | Weight | Hard veto floor | Criterion |
| :--- | :--- | ---: | ---: | :--- |
| $C_1$ | `causal_continuity` | `0.35` | `< 0.45` or zero verified anchors | Attaches to at least one explicit anchor in $\mathcal{A}(u)$ through one of the four drill-down operators. |
| $C_2$ | `mechanistic_framing` | `0.25` | `< 0.45` | Interrogates interacting variables, causal loops, comparisons, or intervention levers suited to an interactive diagram rather than trivia or static lists. |
| $C_3$ | `domain_integrity` | `0.25` | `< 0.55` | Stays inside the same explanatory domain and blocks accidental keyword homonymy or surface lexical drift. |
| $C_4$ | `scope_discipline` | `0.15` | `< 0.40` | Deepens, compares, or extends the thread's causal envelope rather than expanding into an encyclopedic survey. |

### Deterministic Python adjudication and rejection payload

Python computes the final `RelationDecision` directly from the verified evidence and scores rather than trusting an unconstrained model verdict:

$$S = 0.35\,C_1 + 0.25\,C_2 + 0.25\,C_3 + 0.15\,C_4$$

1. Verified anchor intersection: intersect the model's `matched_anchor_ids` against the actual anchor IDs present in $\text{Anchors}(\mathcal{A}(u))$ and discard hallucinated IDs.
2. Priority-ordered hard veto floors:
   * `C_3 < 0.55` and `len(verified_anchors) == 0` produces `REJECT` (`DOMAIN_JUMP`).
   * `C_3 < 0.55` and `len(verified_anchors) > 0` produces `REJECT` (`SURFACE_LEXICAL_DRIFT`).
   * `C_1 < 0.45` or `len(verified_anchors) == 0` produces `REJECT` (`DOMAIN_JUMP` if `C_3 < 0.65`, otherwise `WEAK_RELATION`).
   * `C_2 < 0.45` produces `REJECT` (`NON_MECHANISTIC_OR_TRIVIA`).
   * `C_4 < 0.40` produces `REJECT` (`SCOPE_EXPLOSION`).
3. Composite score tiers (evaluated only when all hard floors pass):
   * `ACCEPT_DIRECT`: $S \ge 0.78$ and $C_1 \ge 0.70$. Proceeds directly to `GENERATE_ARTIFACT`.
   * `ACCEPT_BRIDGED`: $0.60 \le S < 0.78$, or $S \ge 0.78$ with $0.45 \le C_1 < 0.70$. Transitions through `SYNTHESIZE_BRIDGE`, requiring a non-empty `bridge_statement` (naming the parent anchors, causal link, and newly modeled dynamics) and optional `bridged_prompt`. The bridge statement is passed into `GenerateNodeRequest` and displayed as a badge in the preview reader.
   * `REJECT`: $S < 0.60$ produces `WEAK_RELATION`.

Every `REJECT` outcome returns a `RelationRejection` containing `rejection_code`, `scores` (`c1..c4`, `composite`, `failed_floors`), a concise `diagnosis`, and 2 to 3 `reformulation_suggestions` that re-anchor salvageable angles to $\text{Anchors}(\mathcal{A}(u))$ (or advise starting a new session with `boom drill "<new topic>"` on `DOMAIN_JUMP`). The cursor remains at $u$, and a `RejectedAttempt` is appended to `u.rejected_attempts`.

### Verification matrix against the psychology corpus

| Custom user input | Expected decision | Expected code or operator | Rationale |
| :--- | :--- | :--- | :--- |
| "How does oscillation between grandiose and vulnerable states unfold under acute status loss?" | `ACCEPT_DIRECT` | `mediator_micro_zoom` | Directly attaches to Follow-up B's `oscillate` and `shared_ego_threat` anchors. |
| "How do identical maternal overprotection and coldness pathways diverge between sons and daughters?" | `ACCEPT_DIRECT` | `comparative_intervention` | Directly promotes Root's gender-socialization caveat. |
| "Which clinical interventions dismantle the false self forged under maternal conditional regard?" | `ACCEPT_BRIDGED` | `comparative_intervention` | Shifts from etiology to repair while linking explicitly to `false_self` and `conditional_regard`. |
| "How do adult sons of enmeshing mothers and passive fathers parent their own children?" | `ACCEPT_BRIDGED` | `moderator_expansion` | Extends Follow-up A's family triad forward one generation with an explicit bridge statement. |
| "Explain how Linux namespaces isolate container processes." | `REJECT` | `domain_jump` | Zero domain or anchor overlap ($C_1 \approx 0, C_3 \approx 0$). |
| "What are the best negotiation tactics to win a corporate workplace promotion?" | `REJECT` | `surface_lexical_drift` | Shares `workplace` and `promotion` vocabulary from Follow-up B while abandoning narcissistic dynamics ($C_3 < 0.55$). |
| "List 10 famous historical figures or celebrities who were narcissists." | `REJECT` | `non_mechanistic_or_trivia` | Requests biographical trivia without interacting causal variables ($C_2 < 0.45$). |
| "Summarize the entire history of clinical psychology and every DSM-5 personality disorder." | `REJECT` | `scope_explosion` | Discards thread dynamics for an unanchored encyclopedic survey ($C_4 < 0.40$). |

## Gemini 4 Neon (`XHIGH`) multi-driver architecture

All inference passes through the async `NeonBackend` protocol in `boom_drill.backends.base` (`check_health`, `expand_seed`, `evaluate_relation`, `generate_node`, `aclose`, and async context manager methods). `BackendRegistry` registers five built-in drivers (`agy`, `genai`, `antigravity-sdk`, `replay`, `mock`) and discovers third-party plugins via `importlib.metadata.entry_points(group="boom_drill.backends")`.

When `--backend auto` is selected, `auto_select_backend` resolves drivers in strict order:

1. `agy` if `agy` is on `PATH` (or at `~/.local/bin/agy`) and `agy login --status` exits `0` (using the signed-in Google OAuth subscription at zero marginal API cost).
2. `genai` if Gemini API credentials exist via `keyring`, `GEMINI_API_KEY`, Vertex ADC (`GOOGLE_GENAI_USE_VERTEXAI=true`), or a `0600` XDG credentials file.
3. `antigravity-sdk` if `google-antigravity>=0.1.24` is installed and API key or Vertex ADC credentials are present.
4. Otherwise raise `BackendUnavailableError` with setup instructions (`agy login`, `GEMINI_API_KEY`, or `--backend replay` for offline sessions).

| Dimension | `AgyCliBackend` (`agy` CLI) | `GenAIBackend` (`google-genai`) | `AntigravitySdkBackend` (`google-antigravity`) | `ReplayBackend` | `MockBackend` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Execution model | Subprocess (`stream-json` NDJSON over stdin/stdout) | Direct HTTPS (`interactions.create` or `generateContent`) | In-process async Python driving Go `localharness` over local WebSocket | Offline local playback of `../psychology/` via `CorpusParser` | In-memory programmable test double |
| Auth and billing | Signed-in Google OAuth keyring (or BYOK `GEMINI_API_KEY` / `AGY_ADC_AUTH`) | `GEMINI_API_KEY` or Vertex AI ADC (paid tier required for Neon) | `GEMINI_API_KEY`, Vertex Express key, or GCP ADC | None (offline) | None (offline) |
| Exact `XHIGH` config | `--model gemini-4-neon-xhigh` (or `--model gemini-4-neon --effort xhigh`) | Interactions: `generation_config={"thinking_level": "xhigh"}`; `generateContent`: `ThinkingLevel.XHIGH` | `GeminiModelOptions(thinking_level=ThinkingLevel.EXTRA_HIGH)` (`>=0.1.24`) | Deterministic local rules | Deterministic test fixture |
| Context and output limits | Up to 512K context window | 1M unified context; 65,536 sync output cap; up to 1M with `background=True` | 1M unified; default 65,535 step cap | Local corpus files | In-memory |
| Structured output | `--json-schema <file>` -> `.structured_output` | `response_format` (Interactions) or `response_json_schema` (`generateContent`) | `response_schema=PydanticModel` via `finish` tool | Pydantic models directly | Pydantic models directly |
| Thinking telemetry | `usage.thinking_tokens` (no raw thought stream in `stream-json`) | `thinking_summaries: "auto"` SSE deltas or `part.thought` chunks | Real-time `response.thoughts` stream | Zero tokens | Configurable synthetic telemetry |

### `AgyCliBackend` (`agy` CLI)

`AgyCliBackend` wraps the verified `agy` CLI (`v1.6.2+`) for zero-marginal-cost execution on signed-in Linux hosts:

* Model and effort selection: passes `--model gemini-4-neon-xhigh` alone (or base `--model gemini-4-neon --effort xhigh`). Passing an effort-suffixed slug with a conflicting `--effort` (for example, `--model gemini-4-neon-medium --effort xhigh`) fails with exit code `1`, so `AgyCliBackend` guards against mismatched combinations.
* Transport, schema inlining, and prompt size safety: runs in `stream-json` mode by default (`agy --model gemini-4-neon-xhigh --input-format stream-json --output-format stream-json --json-schema <tmp_schema.json> --disable-slash-commands --no-server --settings <lockdown_json>`), omitting `-p` because `-p` prompts are dropped in `stream-json` input mode and avoiding `-p -` because `agy` sends literal `"-"` rather than reading stdin. Because `agy`'s `finish` tool validator does not resolve local `$ref` pointers emitted by Pydantic's `model_json_schema()`, `AgyCliBackend` recursively inlines all `#/$defs/...` `$ref` entries and strips `$defs` before writing `<tmp_schema.json>`. Sending the prompt as an NDJSON line (`{"event":"user","message":{"content":"..."}}`) on stdin bypasses Linux's 128 KiB `MAX_ARG_STRLEN` argument limit and leading-dash parsing ambiguity. An optional `print_json` fallback passes `-p=<prompt>` only for prompts under 64 KiB.
* Read-only tool lockdown and plugin-footer immunity: passes ephemeral `--settings '{"toolPermission":"strict","disableSlashCommands":true,"permissions":{"deny":["command(*)","write_file(*)"]}}'` (never mutating `~/.gemini/antigravity-cli/settings.json`), and validates `result.structured_output` exclusively rather than parsing free-text `result.response`, preventing installed user plugins (such as activity-audit footers) from breaking JSON extraction.
* Timeout, process-group cleanup, and health checks: defaults to a 900-second (15-minute) timeout for `XHIGH` reasoning, spawns `agy` with `start_new_session=True`, and tears down canceled or timed-out runs via `os.killpg(pgid, SIGINT)` (3s grace) -> `SIGTERM` (2s grace) -> `SIGKILL` + `wait()` so no orphaned subprocesses survive. `check_health()` runs `agy login --status` and optionally queries `agy usage --json`.

### `GenAIBackend` (`google-genai`)

`GenAIBackend` targets `models/gemini-4-neon` directly via `google-genai` (1M unified context, 65,536 synchronous output cap covering both thinking and final output tokens):

* Timeout and Neon parameter guards: initializes the client with `types.HttpOptions(timeout=900_000)` (milliseconds, equal to 15 minutes) and defaults `max_output_tokens=65536` so `XHIGH` reasoning does not truncate early. It omits `temperature`, `top_p`, `top_k` (silently ignored in range, HTTP 400 out of range) and never sends `thinking_budget`, `thinking_level="minimal"`, or `cached_content` (all rejected by Gemini 4 Neon).
* Version-aware `XHIGH` dispatch: defaults to `api_mode="interactions"`, calling `client.interactions.create(model="gemini-4-neon", ..., generation_config={"thinking_level": "xhigh", "thinking_summaries": "auto", "max_output_tokens": ...}, background=config.background_decode)`. This path runs cleanly without warnings on both `google-genai 2.34.0` and `>=3.12.0`, and setting `background=True` enables long decodes beyond 64K tokens (polling `client.interactions.get(id=...)` with exponential backoff). In `api_mode="generate_content"`, the driver checks `getattr(types.ThinkingLevel, "XHIGH", None)` to use the native enum member on `google-genai>=3.12.0` or suppress the known `CaseInSensitiveEnum` warning on `2.34.0`.

### `AntigravitySdkBackend` (`google-antigravity`)

`AntigravitySdkBackend` supports embedded agent execution via `google-antigravity` when API keys or Vertex ADC are configured. On startup it checks `importlib.metadata.version("google-antigravity") >= (0, 1, 24)`. Older releases (such as `0.1.22`) send `"extra_high"` instead of `"xhigh"` to `localharness` and have incomplete subprocess teardown, so the driver raises `BackendVersionError` on `<0.1.24` with upgrade guidance. When `>=0.1.24` is installed, it configures `LocalAgentConfig` with `ModelTarget(name="gemini-4-neon", endpoint=GeminiAPIEndpoint(options=GeminiModelOptions(thinking_level=ThinkingLevel.EXTRA_HIGH)))`, `response_schema=PydanticModel`, `policies=[policy.deny_all(), policy.allow(BuiltinTools.FINISH.value)]`, valid auth covering both `ModelType.TEXT` and `ModelType.IMAGE` targets, and an absolute `app_data_dir` under `$XDG_STATE_HOME/boom-drill/ag-sdk`.

### `ReplayBackend` and `MockBackend`

`ReplayBackend` provides deterministic offline operation with zero API calls by reading the reference visual diagram parts in [`../psychology/`](../psychology/) through `CorpusParser` (no hardcoded HTML blobs in Python source). It expands `"narcissism"` with rank 1 matching [`interactive_visual_im_aaf30a58e9e55b7c.html`](../psychology/interactive_visual_im_aaf30a58e9e55b7c.html), serves its authentic anchors and three ranked follow-ups (leading directly to [`interactive_visual_im_c6a462a14546fbbd.html`](../psychology/interactive_visual_im_c6a462a14546fbbd.html) and [`interactive_visual_im_357e7709832db0ea.html`](../psychology/interactive_visual_im_357e7709832db0ea.html)), implements a local semantic scorer matching all eight rows of the Relation Gate verification matrix, and synthesizes valid `portable_v1` SVG diagrams for accepted novel custom follow-ups.

`MockBackend` is an in-memory test double that emits minimal `portable_v1` artifacts passing every `ArtifactValidator` check, accepts programmable `SeedExpandResponse` and `RelationGateResponse` fixtures, and supports fault injection (`inject_invalid_html_once=True` to test the repair loop, plus timeout and schema failures).

## Linux-only runtime design and CLI architecture

### XDG Base Directory v0.8 layout

`boom_drill.linux.xdg` follows the Freedesktop XDG Base Directory Specification (v0.8) and never writes dotfiles directly in `$HOME`. Per the specification, any `$XDG_*_HOME` environment variable that is empty or relative (not starting with `/`) is ignored and falls back to its default path.

| XDG variable | Fallback path | Mode | Contents |
| :--- | :--- | :--- | :--- |
| `$XDG_CONFIG_HOME` | `~/.config/boom-drill` | Dir `0700`; creds `0600` | `config.toml`, optional headless `credentials.json` |
| `$XDG_DATA_HOME` | `~/.local/share/boom-drill` | Dir `0700` | `sessions/<session_id>/artifacts/interactive_visual_im_<16hex>.html` and compiled `index.html` |
| `$XDG_STATE_HOME` | `~/.local/state/boom-drill` | Dir `0700` | `sessions/<session_id>.json`, `index.json`, `sessions.lock`, `ag-sdk/` |
| `$XDG_CACHE_HOME` | `~/.cache/boom-drill` | Dir `0700` | Regenerable metadata caches (safe to delete) |
| `$XDG_RUNTIME_DIR` | `/run/user/$UID/boom-drill` (fallback `mkdtemp` `0700`) | Owned by `$UID`, `0700` | Ephemeral preview port/PID files and runtime lockfiles |

`runtime_dir()` verifies that the resolved directory is owned by `os.getuid()` and has zero group/other permission bits (`(st_mode & 0o077) == 0`); otherwise it falls back to a private `0700` temporary directory.

### Atomic writes, locking, and credential handling

`boom_drill.linux.fs` never truncates files in place. `atomic_write_bytes` creates a temporary file inside `target.parent` via `tempfile.mkstemp` (guaranteeing the same mount so `rename(2)` never returns `EXDEV`), applies `os.fchmod(fd, mode)` before writing sensitive bytes, writes and flushes, calls `os.fsync(fd)`, swaps the file into place with `os.replace`, and optionally calls `os.fsync` on the parent directory descriptor. Any `BaseException` unlinks the temporary file cleanly. `file_lock` wraps `fcntl.flock(fd, fcntl.LOCK_EX)` around shared `index.json` and session file updates.

`boom_drill.linux.credentials` resolves direct Gemini credentials in strict precedence:

1. Linux Secret Service via D-Bus (`keyring`, backed by GNOME Keyring or KWallet).
2. Standard environment variables (`GEMINI_API_KEY`, or Vertex AI ADC via `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, and `GOOGLE_APPLICATION_CREDENTIALS`).
3. Headless fallback file `$XDG_CONFIG_HOME/boom-drill/credentials.json`, refusing to load if group or world permission bits are set (`mode & 0o077 != 0`).

Secrets are held in `pydantic.SecretStr`, scrubbed by `scrub_secrets()` before logging or rendering error panels, and never passed in command-line `argv` (which is readable through `/proc/<pid>/cmdline`).

### Loopback preview server and detached `xdg-open`

`boom_drill.preview.server` runs a `ThreadingHTTPServer(("127.0.0.1", port), Handler)` bound exclusively to loopback, defaulting to port `0` (OS-assigned ephemeral port). Security hardening on every request includes:

* Host-header validation rejecting any request whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` with HTTP `403` to block DNS rebinding.
* Optional per-launch URL token (`secrets.token_urlsafe(16)`) validated via `hmac.compare_digest`.
* Response headers `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`.
* Filesystem path canonicalization using `Path.resolve().is_relative_to(allowed_root)` to block `../` traversal and symlink escapes with HTTP `400` or `404`.

The `/view/<node_id>` reader shell renders the parsed `Prompt:`, an optional Bridge badge when `ACCEPT_BRIDGED`, DAG parent/sibling navigation links, a light/dark theme toggle, and `markdown-it-py` (`MarkdownIt("commonmark", {"html": False}).enable("table")`) HTML for `Answer:` split cleanly at the `---` widget slot. Inside that slot, `<iframe id="diagram-frame" src="/raw/<node_id>" sandbox="allow-scripts allow-same-origin">` listens for `widget-resize` messages to auto-size its height and forwards `APPLY_THEME` on theme toggles. This renders both `portable_v1` artifacts and unmodified 200 KB files in [`../psychology/`](../psychology/) cleanly.

`boom_drill.preview.browser` launches `xdg-open` only when `--no-open` is unset, `CI` is unset, `DISPLAY` or `WAYLAND_DISPLAY` is active (skipping raw SSH sessions without forwarded displays), and `xdg-open` is available. It spawns `xdg-open` detached (`stdin=DEVNULL`, `stdout=DEVNULL`, `stderr=DEVNULL`, `start_new_session=True`, `close_fds=True`) so browser stderr warnings cannot corrupt the terminal and `Ctrl+C` in the CLI does not terminate the browser. Preview URLs print exclusively to `stderr`.

### POSIX streams, signals, and CLI surface

`boom_drill.cli.console` enforces stream separation: `stdout` emits only machine-readable `--json` payloads or requested file paths, while `stderr` renders Rich panels, progress spinners, follow-up menus, Relation Gate scorecards, preview URLs, and diagnostics. It checks `isatty()` independently per stream, honors `NO_COLOR`, `FORCE_COLOR`, and `TERM=dumb`, suppresses `BrokenPipeError` tracebacks on closed downstream pipes, implements double-`SIGINT` and `SIGTERM` shutdown, and returns standard POSIX exit codes (`0` success, `1` runtime/API error, `2` usage/validation error, `130` `SIGINT`, `143` `SIGTERM`).

| Command | Purpose | Key options |
| :--- | :--- | :--- |
| `boom publish TARGET` | Compile visual diagram parts (dir or single `.html`) or a saved session ID into a 4-section visual HTML document and optional `public/` portal entry | `--out`/`-o`, `--embed linked\|srcdoc` (default `linked`), `--copy-diagrams/--no-copy-diagrams`, `--public-root`, `--collection`, `--title`, `--root-id`, `--offline-html/--no-offline-html`, `--open/--no-open`, `--json` |
| `boom drill [PROMPT_OR_WORD]` | Interactive multi-step diagram drill-down REPL (auto-writes diagram parts and `index.html`) | `--backend auto\|agy\|genai\|antigravity-sdk\|replay\|mock`, `--corpus-dir`, `--out-dir`, `--public-root`, `--collection`, `--auto-expand/--no-auto-expand`, `--offline-html/--no-offline-html`, `--preview/--no-preview`, `--open/--no-open`, `--resume`, `--max-depth`, `--json` |
| `boom ask PROMPT_OR_WORD` | Single-step non-interactive execution (auto-writes diagram part and `index.html`) | `--backend`, `--corpus-dir`, `--session`, `--parent`, `--auto-expand/--no-auto-expand`, `--offline-html/--no-offline-html`, `--out`, `--public-root`, `--collection`, `--json` |
| `boom inspect PATH` | Parse and validate an `.html` visual diagram part or directory (prefers `interactive_visual_im_*.html` in directories) | `--strict`, `--json` |
| `boom import-corpus DIR` | Import `interactive_visual_im_*.html` diagram parts into a session DAG and compile its `index.html` | `--session-id`, `--root-id`, `--json` |
| `boom preview TARGET` | Start loopback preview server and launch `xdg-open` for a diagram part, dir, or session | `--port` (default `0`), `--open/--no-open`, `--token/--no-token`, `--node` |
| `boom sessions [list\|tree\|show\|delete]` | Inspect or remove saved exploration sessions under `$XDG_STATE_HOME` | `--node` (on `show`), `--json` |
| `boom doctor` | Diagnose Python runtime, `agy` auth/quota, SDK versions, XDG dirs, `xdg-open`, keyring | `--json` |

## Package layout and extensibility guide

The package resides under `src/boom_drill/` with console scripts `boom` and `boom-drill` declared in `pyproject.toml`:

```text
src/boom_drill/
├── models/domain.py             # Pydantic v2 schemas, enums, DAG models, backend I/O contracts
├── linux/                       # xdg.py, fs.py, credentials.py
├── corpus/parser.py             # Dual-comment parser, sanitizer, anatomy analyzer
├── html/                        # runtime.py (portable_v1), packer.py, validator.py, document.py (4-section compiler & portal)
├── session/                     # graph.py (DAG traversal/mutations), store.py (atomic XDG persistence & public/ index)
├── prompts/templates.py         # Seed, 5-movement answer/SVG widget, and Relation Gate prompts
├── engine/                      # seed.py, relation_gate.py, followup_ranker.py, orchestrator.py
├── backends/                    # base.py, agy_cli.py, genai_api.py, antigravity_sdk.py, replay.py, mock.py
├── preview/                     # server.py (loopback HTTP reader shell), browser.py (detached xdg-open)
└── cli/                         # console.py, render.py, app.py (Typer CLI incl. publish)
```

### Adding a custom backend plugin

External packages can add new inference drivers without modifying `boom-drill` source code by implementing the `NeonBackend` protocol and exposing a factory through Python entry points.

1. Implement a class satisfying `boom_drill.backends.base.NeonBackend` (`name: str`, async `check_health()`, `expand_seed(request)`, `evaluate_relation(request)`, `generate_node(request)`, `aclose()`, and async context manager methods) returning the pinned Pydantic models (`SeedExpandResponse`, `RelationGateResponse`, `GenerateNodeResponse`).
2. Expose a factory function accepting `BackendConfig` and returning an instance of your driver.
3. Register the entry point in the plugin package's `pyproject.toml`:

```toml
[project.entry-points."boom_drill.backends"]
my-neon-proxy = "my_plugin.backend:create_backend"
```

After installing the plugin package into the same environment, `BackendRegistry` discovers `"my-neon-proxy"` automatically and `boom drill --backend my-neon-proxy` activates it.

### Adding custom domains and prompt profiles

`boom-drill` is domain-agnostic. To adapt it to a new domain (such as distributed systems, immunology, macroeconomic policy, or constitutional law):

* Import any collection of dual-comment `interactive_visual_im_<16hex>.html` visual diagram parts via `boom import-corpus <dir>` (or publish them directly with `boom publish <dir> --public-root public`) to inspect them, compile their 4-section visual HTML document, preview them locally, or branch new follow-ups from any imported node.
* Customize system instructions or add domain-specific seed examples in `boom_drill.prompts.templates`, keeping the five-movement answer structure, typed `CausalAnchor` kinds, and four `FollowUpOperator` definitions intact so `followup_ranker` and `RelationGate` continue to operate without schema changes.
* Tune Relation Gate thresholds in `BackendConfig` / `RelationGate` if a domain requires tighter or looser bridged-extension boundaries while keeping Python-enforced veto floors active.

### Adding custom diagram topologies

To register a fifth interactive SVG diagram topology beyond the four built-in archetypes:

1. Add a new enum member to `DiagramTopology` in `boom_drill.models.domain` (for example, `CAUSAL_TIMELINE_MATRIX = "causal_timeline_matrix"`).
2. Document its `viewBox`, SVG layering, interactive control pattern, and state schema inside `boom_drill.prompts.templates` so Gemini 4 Neon (`XHIGH`) generates valid inline HTML/CSS/SVG/JS conforming to the 28 Luminous CSS tokens, 13 `.lumi-*` classes, `.textContent`-only DOM updates, and `window.pageVault` `'viz.state'` contract.
3. Add topology detection heuristics in `boom_drill.corpus.parser` and any topology-specific checks in `boom_drill.html.validator`.
4. Add a unit test fixture in `tests/` verifying that packed output passes `validate_artifact_html` with zero error findings in both online and `--offline-html` modes.
