---
name: boom-drill-framework
description: >-
  Workflow, two-tier HTML publication invariants, public/ web root conventions,
  and Gemini 4 Neon (XHIGH) Linux CLI/SDK guardrails for operating, extending,
  and validating the boom-drill Prompt/Answer interactive HTML/SVG diagram
  drill-down framework. Use when running `boom`/`boom-drill`, publishing visual
  HTML documents into `public/`, extending backends or diagram topologies, or
  debugging Neon XHIGH structured output on Linux.
---

# `boom-drill` Framework Workflow & Invariants

## Two-Tier HTML Output Model & `public/` Web Root

* **`psychology/` (`interactive_visual_im_*.html`)**: Treat these files as the
  **visual diagram parts** output from `boom-drill` (each carrying leading
  `<!-- Prompt: ... -->` and `<!-- Answer: ... -->` annotations plus a
  self-contained interactive HTML/SVG diagram). Never overwrite existing
  `interactive_visual_im_*.html` files in place when publishing.
* **Tier 1 — Visual Diagram Parts (`interactive_visual_im_<16hex>.html`)**:
  * Leading `<!-- Prompt:\n...\n-->` and `<!-- Answer:\n...\n-->` before
    `<!DOCTYPE html>`, with literal `-->` neutralized to `→` and `--!>` to
    `—!>` (preserving Markdown `---` dividers).
  * Five-movement `Answer:` structure: concrete opening vignette -> mechanism
    headings -> synthesis/caveats seeding drill-down hooks -> `---` diagram
    intro -> `---` guided interaction callout referencing bold UI controls.
  * `portable_v1` runtime: valid `<head>` CSP, zero `<script src=...>`, zero
    `.innerHTML`/`eval`, inline `<svg viewBox="0 0 W H">` using CSS custom
    property tokens only (zero hardcoded `#hex` inside `<svg>`),
    `.widget-container`, `aria-live="polite"`, and `window.pageVault`
    (`'viz.state'`).
* **Tier 2 — Compiled Visual HTML Documents (`index.html` / `--out <file>.html`)**:
  * Automatically written alongside diagram parts on `boom drill`, `boom ask`,
    and `boom import-corpus`, and publishable via `boom publish TARGET`.
  * Must organize cleanly in visual form:
    1. **Topics of the Prompts** (`#section-topics` — visual hierarchy/tree,
       depth/operator/bridge badges, jump links)
    2. **Prompts** (`#section-prompts` — styled prompt cards + bridge context)
    3. **Answers** (`#section-answers` — safely rendered Markdown prose/tables
       with `MarkdownIt("commonmark", {"html": False}).enable("table")`)
    4. **Diagrams** (`#section-diagrams` — auto-resizing `widget-resize` +
       `APPLY_THEME`/`set-theme` iframe embeds supporting both `linked`
       relative diagram parts and single-file `srcdoc` bundles)
* **Web Server Public Root (`public/`)**:
  * `public/` is the repository's static web server public root (`nginx root`,
    `caddy root`, `python3 -m http.server -d public`), isolating published HTML
    from `src/`, `tests/`, `docs/`, `pyproject.toml`, and `.git/`.
  * Structure: `public/index.html` (root portal rebuilt automatically via
    `render_public_root_index`), `public/<collection>/index.html` (4-section
    visual document), and `public/<collection>/interactive_visual_im_<16hex>.html`.

## Causal Drill-Down & Relation Gate Contracts

* Single-word root inputs expand into 3 mechanistic framings before generation.
* Non-imported nodes carry strictly 2–3 follow-ups spanning distinct operators
  (`moderator_expansion`, `phenotype_bifurcation`, `mediator_micro_zoom`,
  `comparative_intervention`) plus custom prompt input.
* Custom follow-ups pass the hybrid 4-factor Relation Gate
  (`causal_continuity`, `mechanistic_framing`, `domain_integrity`,
  `scope_discipline`) with Python-enforced veto floors; rejected prompts log a
  `RejectedAttempt` and never move the DAG cursor.

## Verified Gemini 4 Neon (`XHIGH`) & Linux CLI Guardrails

* **`agy` CLI (`--model gemini-4-neon-xhigh`):**
  * Recursively inline all `#/$defs/...` `$ref` entries and strip `$defs` before
    writing `--json-schema` (`inline_json_schema()` in `backends/agy_cli.py`).
  * Pass prompts over NDJSON stdin with `--input-format stream-json
    --output-format stream-json --disable-slash-commands --no-server` (never
    `-p -`) and parse `.structured_output` exclusively (immune to plugin
    footers).
  * Keep lockdown `--settings` `permissions.deny` to `["command(*)",
    "write_file(*)"]` (never `"unsandboxed(*)"`).
* **`google-genai` (`gemini-4-neon`):**
  * Set `HttpOptions(timeout=900_000)` (ms). Omit `temperature`, `top_p`,
    `top_k`, `thinking_budget`, `thinking_level="minimal"`, and
    `cached_content`. Prefer Interactions API
    `generation_config={"thinking_level": "xhigh", ...}` on `<3.12.0`.
* **`google-antigravity` SDK:** Require `>=0.1.24` (`0.1.22` sends
  `"extra_high"` instead of `"xhigh"`).
* **CLI Exit Codes:** In `main()` with Typer `app(standalone_mode=False)`,
  propagate returned non-zero `int` exit codes via `sys.exit(result)`.

## Verification Commands

```bash
ruff check src tests
pytest -q
boom inspect psychology/ --json
boom publish psychology/ --public-root public --collection psychology --json
boom publish psychology/ --out /tmp/psychology-bundle.html --embed srcdoc --json
python3 -m http.server 8000 -b 127.0.0.1 -d public
```
