"""Rich terminal renderers for boom-drill (strictly bound to stderr)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from boom_drill.models.domain import (
    ExplorationNode,
    ExplorationSession,
    RelationDecision,
    RelationDecisionKind,
    SeedExpansion,
    ValidationReport,
)


def _format_score(score: float, *, floor: float | None = None) -> str:
    label = f"{score:.2f}"
    if floor is not None and score < floor:
        return f"[bold red]{label} (< {floor:.2f})[/bold red]"
    if score >= 0.78:
        return f"[bold green]{label}[/bold green]"
    if score >= 0.60:
        return f"[yellow]{label}[/yellow]"
    return f"[red]{label}[/red]"


def render_seed_candidates(console: Console, expansion: SeedExpansion) -> None:
    """Render the 3 mechanistic framings produced for a single-word seed."""
    table = Table(
        title=f'Single-Word Seed Expansion: "{expansion.seed_word}"',
        show_lines=True,
        expand=True,
    )
    table.add_column("#", style="bold cyan", width=4, justify="center")
    table.add_column("Angle & Domain", style="bold", ratio=2)
    table.add_column("Canonical Prompt & Interacting Variables", ratio=4)
    table.add_column("Topology", style="magenta", ratio=1)

    for cand in expansion.candidates:
        vars_str = ", ".join(cand.interacting_variables)
        body = (
            f"{cand.canonical_prompt}\n"
            f"[dim]Variables:[/dim] {vars_str}\n"
            f"[dim]Why:[/dim] {cand.rationale}"
        )
        angle = f"{cand.angle_title}\n[dim]{cand.domain}[/dim]"
        table.add_row(
            f"[{cand.rank}]",
            angle,
            body,
            cand.recommended_topology.value,
        )

    console.print(table)
    console.print(
        "[dim]Choose [bold][1][/bold]..[bold][3][/bold] to expand, "
        "[bold][c][/bold] to enter your own root framing, or [bold][q][/bold] to cancel.[/dim]"
    )


def render_node_presentation(
    console: Console,
    node: ExplorationNode,
    *,
    validation_report: ValidationReport | None = None,
    preview_url: str | None = None,
    document_path: Path | str | None = None,
    public_index_path: Path | str | None = None,
) -> None:
    """Render a newly generated or revisited exploration node summary to stderr."""
    meta = node.diagram_meta
    header_lines = [
        f"[bold]Prompt:[/bold] {node.canonical_prompt}",
        (
            f"[dim]Node:[/dim] [cyan]{node.node_id}[/cyan]  "
            f"[dim]Depth:[/dim] {node.depth}  "
            f"[dim]Flavor:[/dim] {meta.flavor.value}  "
            f"[dim]Topology:[/dim] [magenta]{meta.topology.value}[/magenta]"
        ),
    ]
    console.print(
        Panel(
            "\n".join(header_lines),
            title=f"[bold]{meta.title}[/bold]",
            border_style="cyan",
        )
    )

    if (
        node.relation_decision is not None
        and node.relation_decision.decision == RelationDecisionKind.ACCEPT_BRIDGED
        and node.relation_decision.bridge_statement
    ):
        dec = node.relation_decision
        anchors = ", ".join(dec.matched_anchor_ids) or "none"
        bridge_body = (
            f"[bold]Causal Bridge:[/bold] {dec.bridge_statement}\n"
            f"[dim]Composite S={dec.scores.composite:.2f} | "
            f"Matched anchors: {anchors}[/dim]"
        )
        console.print(
            Panel(
                bridge_body,
                title="[bold yellow]BRIDGE SYNTHESIZED (ACCEPT_BRIDGED)[/bold yellow]",
                border_style="yellow",
            )
        )

    anatomy = node.answer_anatomy
    summary_parts: list[str] = []
    if anatomy.opening_vignette:
        snippet = anatomy.opening_vignette.strip()
        if len(snippet) > 360:
            snippet = snippet[:357].rstrip() + "..."
        summary_parts.append(snippet)

    if anatomy.mechanism_headings:
        headings_block = "\n".join(f"  - {h}" for h in anatomy.mechanism_headings[:8])
        summary_parts.append(f"\n[bold]Mechanisms Covered:[/bold]\n{headings_block}")

    if anatomy.guided_interaction_callout:
        callout = anatomy.guided_interaction_callout.strip()
        if len(callout) > 320:
            callout = callout[:317].rstrip() + "..."
        summary_parts.append(f"\n[bold]Try in Diagram:[/bold] {callout}")

    if summary_parts:
        console.print(
            Panel(
                "\n".join(summary_parts),
                title=f"Answer Summary ({anatomy.word_count} words)",
                border_style="blue",
            )
        )

    footer_items = [
        f"[bold]Visual Diagram Part:[/bold] {meta.artifact_path} ({meta.byte_size:,} bytes)",
    ]
    if document_path is not None:
        footer_items.append(f"[bold]Compiled Visual Document:[/bold] {document_path}")
    if public_index_path is not None:
        footer_items.append(f"[bold]Public Web Root Portal:[/bold] {public_index_path}")
    if validation_report is not None:
        status = (
            "[bold green]PASS[/bold green]"
            if validation_report.passed
            else "[bold red]FAIL[/bold red]"
        )
        err_cnt = sum(1 for i in validation_report.issues if i.severity == "error")
        warn_cnt = sum(1 for i in validation_report.issues if i.severity == "warning")
        footer_items.append(
            f"[bold]Validation:[/bold] {status} (errors={err_cnt}, warnings={warn_cnt})"
        )
    if node.usage is not None:
        u = node.usage
        footer_items.append(
            f"[dim]Usage: {u.backend}/{u.model} ({u.thinking_level.value}) | "
            f"in={u.input_tokens} out={u.output_tokens} think={u.thinking_tokens} | "
            f"{u.duration_seconds:.1f}s[/dim]"
        )
    if preview_url:
        footer_items.append(f"[bold green]Preview:[/bold green] {preview_url}")

    for line in footer_items:
        console.print(line)


def render_action_menu(console: Console, node: ExplorationNode) -> None:
    """Render the strictly 2-3 follow-up suggestions plus [c], [t], [p], [q] actions."""
    table = Table(
        title="Next Drill-Down Directions",
        show_lines=True,
        expand=True,
    )
    table.add_column("#", style="bold green", width=4, justify="center")
    table.add_column("Follow-Up & Prompt", ratio=4)
    table.add_column("Operator / Topology", style="magenta", ratio=2)
    table.add_column("Score", justify="right", width=7)

    for idx, suggestion in enumerate(node.followups, start=1):
        detail = (
            f"[bold]{suggestion.title}[/bold]\n"
            f"{suggestion.prompt}\n"
            f"[dim]{suggestion.rationale}[/dim]"
        )
        meta_col = f"{suggestion.operator.value}\n[dim]{suggestion.target_topology.value}[/dim]"
        table.add_row(
            f"[{idx}]",
            detail,
            meta_col,
            f"{suggestion.composite_score:.2f}",
        )

    console.print(table)
    max_idx = len(node.followups)
    range_hint = f"[1]..[{max_idx}]" if max_idx > 0 else ""
    console.print(
        f"[bold]Actions:[/bold] {range_hint} follow-up  |  "
        "[bold][c][/bold] custom follow-up (Relation Gate)  |  "
        "[bold][t][/bold] tree / backtrack  |  "
        "[bold][p][/bold] preview  |  "
        "[bold][q][/bold] quit"
    )


def render_relation_rejection(console: Console, decision: RelationDecision) -> None:
    """Render a Relation Gate REJECT scorecard with 4-factor scores and 2-3 reformulations."""
    rejection = decision.rejection
    scores = decision.scores
    code_label = rejection.rejection_code.value.upper() if rejection else "REJECTED"

    table = Table(
        title=f"Relation Gate Scorecard — REJECT ({code_label})",
        show_lines=False,
        expand=True,
    )
    table.add_column("Criterion", style="bold")
    table.add_column("Weight", justify="right", width=8)
    table.add_column("Floor", justify="right", width=8)
    table.add_column("Score", justify="right", width=18)

    table.add_row(
        "C1 Causal Continuity",
        "0.35",
        ">= 0.45",
        _format_score(scores.causal_continuity, floor=0.45),
    )
    table.add_row(
        "C2 Mechanistic Framing",
        "0.25",
        ">= 0.45",
        _format_score(scores.mechanistic_framing, floor=0.45),
    )
    table.add_row(
        "C3 Domain Integrity",
        "0.25",
        ">= 0.55",
        _format_score(scores.domain_integrity, floor=0.55),
    )
    table.add_row(
        "C4 Scope Discipline",
        "0.15",
        ">= 0.40",
        _format_score(scores.scope_discipline, floor=0.40),
    )
    table.add_row(
        "Composite Score (S)",
        "1.00",
        ">= 0.60",
        _format_score(scores.composite, floor=0.60),
    )

    console.print(table)

    body_lines: list[str] = []
    if scores.failed_floors:
        body_lines.append(
            f"[bold red]Failed Floors:[/bold red] {', '.join(scores.failed_floors)}"
        )
    if rejection is not None:
        body_lines.append(f"[bold]Diagnosis:[/bold] {rejection.diagnosis}")
        body_lines.append("\n[bold]Suggested Reformulations:[/bold]")
        for idx, suggestion in enumerate(rejection.reformulation_suggestions, start=1):
            body_lines.append(f"  {idx}. {suggestion}")
    body_lines.append("\n[dim]Cursor unchanged — your current diagram thread remains intact.[/dim]")

    console.print(
        Panel(
            "\n".join(body_lines),
            title="[bold red]Follow-Up Rejected by Relation Gate[/bold red]",
            border_style="red",
        )
    )


def render_session_tree(console: Console, session: ExplorationSession) -> None:
    """Render the full exploration DAG as a Rich tree highlighting the active cursor."""
    if not session.root_node_id or session.root_node_id not in session.nodes:
        console.print(f"[dim]Session {session.session_id} has no nodes yet.[/dim]")
        return

    children_by_parent: dict[str, list[str]] = {}
    edge_by_target: dict[str, str] = {}
    for edge in session.edges:
        children_by_parent.setdefault(edge.source_id, []).append(edge.target_id)
        edge_by_target[edge.target_id] = edge.operator.value

    def _node_label(node_id: str) -> Text:
        node = session.nodes[node_id]
        text = Text()
        op = edge_by_target.get(node_id)
        if op:
            text.append(f"[{op}] ", style="magenta")
        text.append(node.node_id, style="bold cyan")
        text.append(f" (d={node.depth}) ", style="dim")
        text.append(node.diagram_meta.title, style="bold")
        if node.rejected_attempts:
            text.append(f" [{len(node.rejected_attempts)} rejected]", style="red")
        if node_id == session.cursor_node_id:
            text.append("  ◀ CURSOR", style="bold green")
        return text

    root_tree = Tree(
        f"[bold]Session {session.session_id}[/bold]"
        + (
            f" — [dim]{session.thematic_envelope.domain}[/dim]"
            if session.thematic_envelope
            else ""
        )
    )

    visited: set[str] = set()

    def _add_subtree(parent_branch: Tree, node_id: str) -> None:
        if node_id in visited or node_id not in session.nodes:
            return
        visited.add(node_id)
        branch = parent_branch.add(_node_label(node_id))
        for child_id in children_by_parent.get(node_id, []):
            _add_subtree(branch, child_id)

    _add_subtree(root_tree, session.root_node_id)
    for orphan_id in session.nodes:
        if orphan_id not in visited:
            _add_subtree(root_tree, orphan_id)

    console.print(root_tree)


def render_session_list(console: Console, sessions: list[dict[str, Any]]) -> None:
    """Render saved exploration sessions as a table."""
    if not sessions:
        console.print("[dim]No saved sessions found.[/dim]")
        return

    table = Table(title="Saved Exploration Sessions", expand=True)
    table.add_column("Session ID", style="bold cyan")
    table.add_column("Domain / Topic", ratio=3)
    table.add_column("Nodes", justify="right", width=7)
    table.add_column("Cursor", style="green")
    table.add_column("Updated", style="dim")

    for item in sessions:
        table.add_row(
            str(item.get("session_id", "")),
            str(item.get("domain") or item.get("core_phenomenon") or "—"),
            str(item.get("node_count", 0)),
            str(item.get("cursor_node_id") or "—"),
            str(item.get("updated_at") or "—"),
        )

    console.print(table)


def render_inspection_reports(console: Console, items: list[dict[str, Any]]) -> None:
    """Render parsed & validated artifact inspection reports."""
    table = Table(title="Artifact Inspection Report", show_lines=True, expand=True)
    table.add_column("File", style="bold cyan", ratio=2)
    table.add_column("Flavor / Topology", ratio=2)
    table.add_column("Prompt & Anatomy", ratio=3)
    table.add_column("Status", width=10, justify="center")
    table.add_column("Issues", ratio=2)

    for item in items:
        passed = bool(item.get("strict_passed", item.get("passed", False)))
        status_str = "[bold green]PASS[/bold green]" if passed else "[bold red]FAIL[/bold red]"
        prompt_str = str(item.get("prompt", ""))
        if len(prompt_str) > 90:
            prompt_str = prompt_str[:87] + "..."
        anatomy = item.get("answer_anatomy", {})
        wc = anatomy.get("word_count", 0)
        summary = f"{prompt_str}\n[dim]{wc} words | {item.get('byte_size', 0):,} bytes[/dim]"

        issues = item.get("issues", [])
        if issues:
            issue_lines = [
                f"[{i.get('severity')}] {i.get('check_id')}: {i.get('message')}"
                for i in issues[:5]
            ]
            if len(issues) > 5:
                issue_lines.append(f"... +{len(issues) - 5} more")
            issues_str = "\n".join(issue_lines)
        else:
            issues_str = "[green]None[/green]"

        table.add_row(
            f"{item.get('filename')}\n[dim]{item.get('node_id')}[/dim]",
            f"{item.get('flavor')}\n[dim]{item.get('topology')}[/dim]",
            summary,
            status_str,
            issues_str,
        )

    console.print(table)


def render_doctor_report(console: Console, report: dict[str, Any]) -> None:
    """Render Linux runtime, backend, XDG, and desktop diagnostics."""
    runtime = report.get("runtime", {})
    console.print(
        Panel(
            f"[bold]Python:[/bold] {runtime.get('python_version')} "
            f"({runtime.get('python_executable')})\n"
            f"[bold]Platform:[/bold] {runtime.get('platform')}\n"
            f"[bold]Recommended Backend:[/bold] "
            f"[bold cyan]{report.get('recommended_backend')}[/bold cyan]",
            title="[bold]boom-drill Doctor — Linux Runtime Diagnostics[/bold]",
            border_style="cyan",
        )
    )

    backends_table = Table(title="Backends & SDK Health", show_lines=True, expand=True)
    backends_table.add_column("Backend", style="bold")
    backends_table.add_column("Available", width=10, justify="center")
    backends_table.add_column("Model / Version", ratio=2)
    backends_table.add_column("Details", ratio=4)

    for name, info in report.get("backends", {}).items():
        ok = bool(info.get("available"))
        badge = "[bold green]READY[/bold green]" if ok else "[yellow]UNAVAILABLE[/yellow]"
        version_or_model = str(info.get("model") or info.get("version") or "—")
        detail = str(info.get("detail") or info.get("message") or "")
        backends_table.add_row(name, badge, version_or_model, detail)

    console.print(backends_table)

    xdg_table = Table(title="XDG Directories & Desktop Preview", expand=True)
    xdg_table.add_column("Item", style="bold")
    xdg_table.add_column("Value")
    for key, val in report.get("xdg", {}).items():
        xdg_table.add_row(f"XDG {key}", str(val))
    desktop = report.get("desktop", {})
    xdg_table.add_row("xdg-open", str(desktop.get("xdg_open") or "not found"))
    xdg_table.add_row(
        "Browser Launch",
        f"{desktop.get('can_open')} ({desktop.get('reason')})",
    )
    creds = report.get("credentials", {})
    xdg_table.add_row(
        "Gemini Credentials",
        f"source={creds.get('source')} api_key={creds.get('has_api_key')} "
        f"vertexai={creds.get('use_vertexai')}",
    )
    console.print(xdg_table)


def render_publish_summary(console: Console, summary: dict[str, Any]) -> None:
    """Render a summary of a compiled visual HTML publication to stderr."""
    lines = [
        f"[bold]Compiled Visual Document:[/bold] {summary.get('output_path')}",
        (
            f"[bold]Embed Mode:[/bold] [cyan]{summary.get('embed_mode')}[/cyan]  "
            f"[bold]Topics:[/bold] {summary.get('topic_count', 0)}  "
            f"[bold]Visual Diagram Parts:[/bold] {len(summary.get('diagram_files', []))}"
        ),
    ]
    copied = summary.get("copied_diagrams") or []
    if copied:
        lines.append(
            f"[bold]Copied Visual Diagram Parts:[/bold] {len(copied)} file(s)"
        )
    if summary.get("public_index_path"):
        lines.append(
            f"[bold]Public Web Root Portal:[/bold] {summary.get('public_index_path')} "
            f"(collection: [magenta]{summary.get('collection')}[/magenta])"
        )

    console.print(
        Panel(
            "\n".join(lines),
            title="[bold]Published Visual HTML Document[/bold]",
            border_style="green",
        )
    )

    topics = summary.get("topics") or []
    if topics:
        table = Table(
            title="Published Topics, Prompts & Visual Diagram Parts",
            show_lines=True,
            expand=True,
        )
        table.add_column("#", style="bold cyan", width=4, justify="center")
        table.add_column("Topic & Node", style="bold", ratio=2)
        table.add_column("Prompt", ratio=3)
        table.add_column("Visual Diagram Part", style="magenta", ratio=2)

        for idx, item in enumerate(topics, start=1):
            prompt_str = str(item.get("prompt", ""))
            if len(prompt_str) > 120:
                prompt_str = prompt_str[:117].rstrip() + "..."
            topic_col = (
                f"{item.get('topic', '—')}\n"
                f"[dim]{item.get('node_id', '')} (depth {item.get('depth', 0)})[/dim]"
            )
            diag_col = str(item.get("diagram_href") or item.get("diagram_filename") or "—")
            table.add_row(str(idx), topic_col, prompt_str, diag_col)

        console.print(table)
