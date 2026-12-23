"""Pure exploration DAG operations over ExplorationSession."""

from __future__ import annotations

from datetime import UTC, datetime

from boom_drill.models.domain import (
    AncestorSummary,
    CausalAnchor,
    ExplorationEdge,
    ExplorationNode,
    ExplorationSession,
    RejectedAttempt,
)


def ancestor_chain(session: ExplorationSession, node_id: str) -> list[ExplorationNode]:
    """Return the ordered path `[root, ..., node]` for `node_id`."""
    if node_id not in session.nodes:
        raise KeyError(f"Unknown node_id {node_id!r} in session {session.session_id}")

    chain: list[ExplorationNode] = []
    visited: set[str] = set()
    current_id: str | None = node_id
    while current_id is not None:
        if current_id in visited:
            raise ValueError(f"Cycle detected in exploration graph at node {current_id!r}")
        if current_id not in session.nodes:
            raise KeyError(f"Broken parent_id link {current_id!r} in session {session.session_id}")
        visited.add(current_id)
        node = session.nodes[current_id]
        chain.append(node)
        current_id = node.parent_id

    chain.reverse()
    return chain


def to_ancestor_summaries(nodes: list[ExplorationNode]) -> list[AncestorSummary]:
    """Convert an ordered chain of exploration nodes into compact `AncestorSummary` objects."""
    return [
        AncestorSummary(
            node_id=node.node_id,
            depth=node.depth,
            canonical_prompt=node.canonical_prompt,
            title=node.diagram_meta.title,
            key_anchors=list(node.extracted_anchors),
        )
        for node in nodes
    ]


def collected_anchors(session: ExplorationSession, node_id: str) -> list[CausalAnchor]:
    """Return deduplicated causal anchors across `ancestor_chain(session, node_id)`."""
    seen: set[str] = set()
    result: list[CausalAnchor] = []
    for node in ancestor_chain(session, node_id):
        for anchor in node.extracted_anchors:
            if anchor.anchor_id not in seen:
                seen.add(anchor.anchor_id)
                result.append(anchor)
    return result


def children_of(session: ExplorationSession, node_id: str) -> list[ExplorationNode]:
    """Return direct child nodes of `node_id` ordered by creation timestamp then ID."""
    if node_id not in session.nodes:
        raise KeyError(f"Unknown node_id {node_id!r} in session {session.session_id}")
    kids = [n for n in session.nodes.values() if n.parent_id == node_id]
    kids.sort(key=lambda n: (n.created_at, n.node_id))
    return kids


def add_node_to_session(
    session: ExplorationSession,
    node: ExplorationNode,
    edge: ExplorationEdge | None = None,
) -> None:
    """Attach `node` (and optional directed `edge`) to `session`, advancing the active cursor."""
    if node.node_id in session.nodes:
        raise ValueError(f"Duplicate node_id {node.node_id!r} in session {session.session_id}")

    if node.parent_id is None:
        if session.root_node_id is not None:
            raise ValueError(
                f"Session {session.session_id} already has root_node_id={session.root_node_id!r}"
            )
        if node.depth != 0:
            raise ValueError(f"Root node must have depth 0, got {node.depth}")
        if edge is not None:
            raise ValueError("Root node cannot have an incoming edge")
        session.root_node_id = node.node_id
    else:
        if node.parent_id not in session.nodes:
            raise KeyError(
                f"Parent node {node.parent_id!r} not found in session {session.session_id}"
            )
        parent = session.nodes[node.parent_id]
        expected_depth = parent.depth + 1
        if node.depth != expected_depth:
            raise ValueError(
                f"Child node depth mismatch: expected {expected_depth}, got {node.depth}"
            )
        if edge is not None:
            if edge.source_id != node.parent_id or edge.target_id != node.node_id:
                raise ValueError(
                    f"Edge ({edge.source_id} -> {edge.target_id}) does not match "
                    f"({node.parent_id} -> {node.node_id})"
                )
            session.edges.append(edge)

    session.nodes[node.node_id] = node
    session.cursor_node_id = node.node_id
    session.updated_at = datetime.now(UTC)


def record_rejected_attempt(session: ExplorationSession, attempt: RejectedAttempt) -> None:
    """Append a rejected custom follow-up attempt to its parent node without moving the cursor."""
    if attempt.parent_node_id not in session.nodes:
        raise KeyError(
            f"Parent node {attempt.parent_node_id!r} not found in session {session.session_id}"
        )
    session.nodes[attempt.parent_node_id].rejected_attempts.append(attempt)
    session.updated_at = datetime.now(UTC)


def move_cursor(session: ExplorationSession, node_id: str) -> ExplorationNode:
    """Backtrack or jump the session cursor to an existing node `node_id`."""
    if node_id not in session.nodes:
        raise KeyError(f"Unknown node_id {node_id!r} in session {session.session_id}")
    session.cursor_node_id = node_id
    session.updated_at = datetime.now(UTC)
    return session.nodes[node_id]


__all__ = [
    "add_node_to_session",
    "ancestor_chain",
    "children_of",
    "collected_anchors",
    "move_cursor",
    "record_rejected_attempt",
    "to_ancestor_summaries",
]
