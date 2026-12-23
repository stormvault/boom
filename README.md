# HTML Boom.
Random HTML file sharing.

https://oss.stormvault.net/boom/...

---

## `boom-drill`: interactive HTML/SVG diagram drill-down CLI

`boom-drill` (`boom` / `boom-drill`) is a Linux-only Python 3.11+ CLI and programming framework built around **Gemini 4 Neon (`XHIGH`)**. Starting from a single word or a domain question, it generates a branching exploration graph of self-contained interactive HTML/SVG diagrams and compiles them into clean visual HTML5 publications ready for static web hosting.

The three interactive HTML files in [psychology/](psychology/) (`interactive_visual_im_aaf30a58e9e55b7c.html`, `interactive_visual_im_c6a462a14546fbbd.html`, and `interactive_visual_im_357e7709832db0ea.html`) are visual diagram parts output by this tool, showing a three-node exploration lineage (`aaf30a58e9e55b7c` -> `c6a462a14546fbbd` and `357e7709832db0ea`). The [psychology/](psychology/) directory stays untouched in Git as a read-only reference output set, while its compiled publication lives under [public/psychology/](public/psychology/).

### Two-tier HTML output model

`boom-drill` separates reusable diagram modules from compiled multi-topic reader documents:

* Visual diagram parts (`interactive_visual_im_<16hex>.html`) are self-contained interactive HTML/SVG modules prefixed with `<!-- Prompt: ... -->` and `<!-- Answer: ... -->` comments. Newly generated diagram parts use the ~12 KB `portable_v1` Luminous runtime with zero external JavaScript libraries, light/dark token styling, `window.pageVault` state persistence, and a `<head>` Content Security Policy. Existing reference diagram parts in [psychology/](psychology/) parse, validate, preview, and publish through the same pipeline.
* Compiled visual HTML documents (`index.html` or `--out <file>.html`) are standalone HTML5 publications (`data-boom-doc="visual_v1"`) that present every exploration in four numbered visual sections readable with zero JavaScript and enhanced with `All 4 Sections` / `Focused Section` tabs, topic filter chips, and light/dark theme controls:
  1. The topics of the prompts (`#section-topics`): visual topic atlas and exploration lineage tree with parent-child connectors, depth, topology, causal operator badges, and jump links.
  2. The prompts (`#section-prompts`): structured prompt cards showing seed-word provenance and causal bridge context linking follow-up prompts to their parent topic.
  3. The answers (`#section-answers`): citation-cleaned Markdown rendered via `markdown-it-py` (opening vignettes, mechanism headings, tables, diagram bridges, guided callouts, and follow-up suggestions).
  4. The diagrams (`#section-diagrams`): auto-resizing, theme-synced embedded visual diagram parts (`widget-resize`, `APPLY_THEME`, and `set-theme` forwarding) in `linked` relative-file mode or self-contained single-file `srcdoc` mode.

Every `boom drill`, `boom ask`, and `boom import-corpus` step automatically writes or refreshes `index.html` alongside the visual diagram parts. You can also compile any diagram-parts directory (such as [psychology/](psychology/)), single diagram file, or saved 16-hex session ID on demand with `boom publish TARGET`.

### Public web root (`public/`)

The repository's web server public document root is [`public/`](public/). Point static web servers directly at `public/` so published HTML sites stay isolated from repository code and metadata (`src/`, `tests/`, `docs/`, `pyproject.toml`, and `.git/` stay outside the served root and return HTTP `404` if requested).

```text
public/
├── index.html                                       # Root visual portal cataloging all published collections
└── psychology/
    ├── index.html                                   # Compiled 4-section visual HTML document
    ├── interactive_visual_im_aaf30a58e9e55b7c.html  # Visual diagram part (root)
    ├── interactive_visual_im_c6a462a14546fbbd.html  # Visual diagram part (follow-up A)
    └── interactive_visual_im_357e7709832db0ea.html  # Visual diagram part (follow-up B)
```

Publishing with `--public-root public` (or setting `BOOM_PUBLIC_ROOT`) writes `<public_root>/<collection>/index.html`, copies linked `interactive_visual_im_*.html` diagram parts into `<public_root>/<collection>/`, and rebuilds [`public/index.html`](public/index.html) by scanning published collections.

Serve `public/` locally or behind a reverse proxy:

```bash
# Built-in Python static server (local testing)
python3 -m http.server 8000 -d public
```

```nginx
# nginx server block
server {
    listen 80;
    server_name oss.stormvault.net;
    root /path/to/boom/public;
    index index.html;
    location / {
        try_files $uri $uri/ =404;
    }
}
```

```caddyfile
# Caddyfile
oss.stormvault.net {
    root * /path/to/boom/public
    file_server
}
```

### Core capabilities

* Single-word seed expansion turns bare terms (such as `"narcissism"`) into 3 mechanistic causal framings before generating a root diagram, keeping explorations centered on interacting variables rather than encyclopedic summaries.
* After each diagram, `boom drill` ranks 2 to 3 follow-ups across four causal operators (`moderator_expansion`, `phenotype_bifurcation`, `mediator_micro_zoom`, `comparative_intervention`), paired with `[c]` custom follow-up, `[t]` DAG tree/backtrack, `[p]` local preview, and `[q]` quit.
* Custom follow-up prompts pass Stage 0 deterministic guards and a four-factor rubric with Python-enforced hard veto floors (`ACCEPT_DIRECT`, `ACCEPT_BRIDGED` with a causal bridge badge, or `REJECT` with a diagnostic scorecard and 2 to 3 reformulations, leaving the active DAG cursor unchanged).
* Multi-driver Gemini 4 Neon (`XHIGH`) backends support local Antigravity CLI (`agy` `--model gemini-4-neon-xhigh`), direct Gemini Developer and Vertex AI API (`google-genai`), guarded embedded SDK (`google-antigravity>=0.1.24`), offline deterministic `replay` over `psychology/`, and in-memory `mock` testing.
* A hardened loopback preview server binds exclusively to `127.0.0.1:0` with `Host` header validation (`403` DNS-rebinding defense), optional per-launch URL tokens (`hmac.compare_digest`), canonical path-traversal guards, and detached `xdg-open`.

---

## Installation

Requires Linux and Python 3.11+.

```bash
pip install -e . --no-build-isolation
```

Optional extras:

```bash
# Direct Gemini API / Vertex AI driver
pip install -e ".[genai]"

# Linux Secret Service keyring integration
pip install -e ".[keyring]"

# Development and test tooling
pip install -e ".[dev]"
```

Verify both console scripts and your local Linux environment:

```bash
boom --help
boom-drill --help
boom doctor
```

---

## Quickstart

### 1. Publish visual diagram parts into the `public/` web root

Compile the three visual diagram parts in [psychology/](psychology/) into [public/psychology/index.html](public/psychology/index.html), copy the diagram parts beside it, rebuild [public/index.html](public/index.html), and serve the public root locally:

```bash
boom publish psychology/ --public-root public --collection psychology
python3 -m http.server 8000 -d public
```

### 2. Publish standalone linked sites or single-file HTML bundles

Write a self-contained static folder (compiled `index.html` plus copied visual diagram parts) or a single-file bundle embedding all interactive diagrams via `srcdoc`:

```bash
boom publish psychology/ --out /tmp/psychology-site/index.html --copy-diagrams
boom publish psychology/ --out /tmp/psychology-bundle.html --embed srcdoc
```

### 3. Inspect visual diagram parts and import into a session DAG

```bash
boom inspect psychology/
boom inspect psychology/ --json
boom import-corpus psychology/
```

### 4. Run an interactive offline replay or live Gemini 4 Neon (`XHIGH`) drill-down

Exercise seed expansion, DAG branching, Relation Gate rejection and bridging, and automatic compilation of both visual diagram parts and `index.html` with zero API calls:

```bash
boom drill "narcissism" --backend replay
```

Or run live via your signed-in `agy` CLI session (or `GEMINI_API_KEY`), optionally publishing directly into `public/`:

```bash
boom drill "narcissism" --backend auto --preview
boom drill "narcissism" --backend auto --public-root public --collection narcissism
```

### 5. Preview any diagram part, directory, or saved session

```bash
boom preview psychology/
boom preview psychology/interactive_visual_im_aaf30a58e9e55b7c.html --token
```

---

## CLI command reference

All commands separate machine-readable output (`stdout`, especially with `--json`) from interactive panels, menus, preview URLs, and diagnostics (`stderr`), honoring `NO_COLOR`, `FORCE_COLOR`, and `TERM=dumb`.

| Command | Purpose | Key options |
| :--- | :--- | :--- |
| `boom publish TARGET` | Compile visual diagram parts (directory or single `.html`) or a saved session ID into a 4-section visual HTML document and optional `public/` portal entry | `--out`/`-o PATH`, `--embed linked\|srcdoc` (default `linked`), `--copy-diagrams/--no-copy-diagrams`, `--public-root PATH`, `--collection SLUG`, `--title TEXT`, `--root-id ID`, `--offline-html/--no-offline-html`, `--open/--no-open`, `--json` |
| `boom drill [PROMPT_OR_WORD]` | Interactive multi-step diagram drill-down REPL (auto-writes diagram parts and compiled `index.html`) | `--backend auto\|agy\|genai\|antigravity-sdk\|replay\|mock`, `--corpus-dir PATH`, `--out-dir PATH`, `--public-root PATH`, `--collection SLUG`, `--auto-expand/--no-auto-expand`, `--offline-html/--no-offline-html`, `--preview/--no-preview`, `--open/--no-open`, `--resume SESSION_ID`, `--max-depth INT`, `--json` |
| `boom ask PROMPT_OR_WORD` | Single-step non-interactive root or session follow-up (auto-writes diagram part and compiled `index.html`) | `--backend`, `--corpus-dir PATH`, `--session SESSION_ID`, `--parent NODE_ID`, `--auto-expand/--no-auto-expand`, `--offline-html/--no-offline-html`, `--out PATH`, `--public-root PATH`, `--collection SLUG`, `--json` |
| `boom inspect PATH` | Parse and validate an `.html` visual diagram part or directory | `--strict`, `--json` |
| `boom import-corpus DIR` | Import `interactive_visual_im_*.html` diagram parts into a session DAG and compile its `index.html` | `--session-id ID`, `--root-id ID`, `--json` |
| `boom preview TARGET` | Launch hardened `127.0.0.1` loopback preview server for a diagram part, directory, or session ID | `--port INT` (default `0`), `--open/--no-open`, `--token/--no-token`, `--node ID` |
| `boom sessions [list\|tree\|show\|delete]` | Manage saved exploration DAG sessions in `$XDG_STATE_HOME/boom-drill` | `--node ID` (on `show`), `--json` |
| `boom doctor` | Check Python/Linux runtime, `agy` OAuth and quota, SDK versions, XDG dirs, and `xdg-open` | `--json` |

---

## Documentation

* [Corpus analysis (`docs/corpus-analysis.md`)](docs/corpus-analysis.md): forensic breakdown of the three visual diagram part outputs in [psychology/](psychology/), the five-movement rhetorical structure, causal drill-down lineage, the 154.5 KB -> 12 KB Portable Luminous Runtime reduction, and 4-section document compilation.
* [Framework architecture (`docs/framework-architecture.md`)](docs/framework-architecture.md): specification of the exploration DAG, twelve-state finite state machine, Relation Gate scoring and veto floors, two-tier HTML output compiler, `public/` web root layout, multi-driver Gemini 4 Neon (`XHIGH`) backends, Linux XDG/security design, and extension points.
* [Published web root portal (`public/index.html`)](public/index.html) and [compiled psychology publication (`public/psychology/index.html`)](public/psychology/index.html): live static outputs generated by `boom publish`.
