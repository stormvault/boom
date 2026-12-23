"""Tests for the hardened loopback preview server and detached Linux xdg-open launcher."""

from __future__ import annotations

import http.client
import io
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from boom_drill.corpus.parser import parse_artifact_file
from boom_drill.models.domain import (
    DiagramArtifactMeta,
    ExplorationEdge,
    ExplorationNode,
    ExplorationSession,
    FollowUpOperator,
    FollowUpSuggestion,
    InputKind,
    RelationDecision,
    RelationDecisionKind,
    RelationScores,
    SessionState,
    ThematicEnvelope,
)
from boom_drill.preview.browser import can_open_browser, open_in_browser
from boom_drill.preview.server import PreviewServer, split_answer_at_widget_slot

CORPUS_DIR = Path("/home/self/git/boom/psychology")
ROOT_ID = "aaf30a58e9e55b7c"
CHILD_A_ID = "c6a462a14546fbbd"
CHILD_B_ID = "357e7709832db0ea"


def _http_get(
    port: int,
    path: str,
    *,
    host: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers: dict[str, str] = {}
    if host is not None:
        headers["Host"] = host
    try:
        conn.putrequest("GET", path, skip_host=(host is not None))
        for k, v in headers.items():
            conn.putheader(k, v)
        conn.endheaders()
        resp = conn.getresponse()
        body = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, body
    finally:
        conn.close()


def test_split_answer_at_widget_slot_variants() -> None:
    two_hr = (
        "## Overview\n\n"
        "| Col A | Col B |\n"
        "| --- | --- |\n"
        "| 1 | 2 |\n\n"
        "---\n\n"
        "Explore the diagram below.\n\n"
        "---\n\n"
        "Try clicking **Button A**."
    )
    before, intro, after = split_answer_at_widget_slot(two_hr)
    assert "| --- | --- |" in before
    assert intro == "Explore the diagram below."
    assert after == "Try clicking **Button A**."

    one_hr = (
        "## Root Prose\n\nDetails here.\n\n"
        "---\n\n"
        "Use the interactive explorer below.\n\n"
        "Try toggling **Overprotection** alongside **Coldness**."
    )
    before1, intro1, after1 = split_answer_at_widget_slot(one_hr)
    assert "Root Prose" in before1
    assert intro1 == "Use the interactive explorer below."
    assert "**Overprotection**" in after1

    fenced = "Intro\n```md\n---\n```\nBody"
    before_f, intro_f, after_f = split_answer_at_widget_slot(fenced)
    assert "```md" in before_f
    assert intro_f == ""
    assert after_f == ""


def test_preview_server_serves_legacy_corpus_and_security_headers() -> None:
    with PreviewServer(port=0) as server:
        entries = server.register_directory(CORPUS_DIR)
        assert len(entries) == 3
        assert server.port > 0
        assert server.base_url == f"http://127.0.0.1:{server.port}"

        status, headers, body = _http_get(
            server.port,
            f"/view/{ROOT_ID}",
            host=f"127.0.0.1:{server.port}",
        )
        assert status == 200
        assert headers["cache-control"] == "no-store"
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["x-frame-options"] == "DENY"

        html_text = body.decode("utf-8")
        assert "Prompt:" in html_text
        assert (
            "mothers&#x27; characteristics" in html_text
            or "mothers' characteristics" in html_text
        )
        assert 'id="diagram-frame"' in html_text
        assert f'src="/raw/{ROOT_ID}"' in html_text
        assert 'sandbox="allow-scripts allow-same-origin"' in html_text
        assert "widget-resize" in html_text
        assert "APPLY_THEME" in html_text
        assert 'id="theme-toggle"' in html_text
        # Root single-HR answer should render intro before iframe and callout after iframe
        assert html_text.index("interactive pathway explorer below") < html_text.index(
            'id="diagram-frame"'
        )
        assert html_text.index('id="diagram-frame"') < html_text.index(
            "Try toggling <strong>Overprotection</strong>"
        )

        # Localhost Host header is also accepted
        status_lh, _, _ = _http_get(
            server.port,
            f"/view/{CHILD_B_ID}",
            host=f"localhost:{server.port}",
        )
        assert status_lh == 200

        # Child B GFM table renders into HTML <table>
        status_b, _, body_b = _http_get(
            server.port,
            f"/view/{CHILD_B_ID}",
            host=f"127.0.0.1:{server.port}",
        )
        assert status_b == 200
        html_b = body_b.decode("utf-8")
        assert "<table>" in html_b
        assert "Grandiose (Overt) Narcissism" in html_b

        # /raw/<node_id> returns the exact unmodified legacy file bytes
        raw_status, raw_headers, raw_body = _http_get(
            server.port,
            f"/raw/{ROOT_ID}",
            host=f"127.0.0.1:{server.port}",
        )
        assert raw_status == 200
        assert raw_headers["cache-control"] == "no-store"
        assert raw_headers["x-content-type-options"] == "nosniff"
        assert raw_headers["x-frame-options"] == "SAMEORIGIN"
        expected_bytes = (CORPUS_DIR / f"interactive_visual_im_{ROOT_ID}.html").read_bytes()
        assert raw_body == expected_bytes


def test_preview_server_blocks_dns_rebinding_and_path_traversal() -> None:
    with PreviewServer(port=0) as server:
        server.register_file(CORPUS_DIR / f"interactive_visual_im_{ROOT_ID}.html")

        # DNS rebinding: spoofed Host header must be rejected with 403
        status_evil, headers_evil, _ = _http_get(
            server.port,
            f"/view/{ROOT_ID}",
            host="evil.example",
        )
        assert status_evil == 403
        assert headers_evil["cache-control"] == "no-store"
        assert headers_evil["x-content-type-options"] == "nosniff"

        status_wrong_port, _, _ = _http_get(
            server.port,
            f"/view/{ROOT_ID}",
            host="127.0.0.1:9999",
        )
        assert status_wrong_port == 403

        # Path traversal attacks must be rejected with 400/404
        for bad_path in (
            "/raw/../../etc/passwd",
            "/raw/%2e%2e/%2e%2e/etc/passwd",
            "/view/../../etc/passwd",
            "/raw/not-valid-hex",
        ):
            st, hdrs, _ = _http_get(server.port, bad_path, host=f"127.0.0.1:{server.port}")
            assert st in {400, 404}, f"Expected 400/404 for {bad_path}, got {st}"
            assert hdrs["x-content-type-options"] == "nosniff"

        # Unknown valid-hex node ID returns 404
        st_404, _, _ = _http_get(
            server.port,
            "/raw/0123456789abcdef",
            host=f"127.0.0.1:{server.port}",
        )
        assert st_404 == 404

        # resolve_allowed_path rejects paths outside registered roots
        assert server.resolve_allowed_path(Path("/etc/passwd")) is None


def test_preview_server_enforces_optional_url_token() -> None:
    with PreviewServer(port=0, require_token=True) as server:
        assert server.token is not None and len(server.token) >= 16
        server.register_file(CORPUS_DIR / f"interactive_visual_im_{ROOT_ID}.html")

        host = f"127.0.0.1:{server.port}"

        # Missing token -> 403
        st_no_tok, _, _ = _http_get(server.port, f"/view/{ROOT_ID}", host=host)
        assert st_no_tok == 403

        # Wrong token -> 403
        st_bad_tok, _, _ = _http_get(server.port, f"/view/{ROOT_ID}?token=wrong", host=host)
        assert st_bad_tok == 403

        # Valid query token -> 200 and propagates token to iframe src
        st_ok, _, body_ok = _http_get(
            server.port,
            f"/view/{ROOT_ID}?token={server.token}",
            host=host,
        )
        assert st_ok == 200
        assert f'src="/raw/{ROOT_ID}?token={server.token}"' in body_ok.decode("utf-8")

        # Valid /t/<token>/... path prefix -> 200
        st_prefix, _, _ = _http_get(
            server.port,
            f"/t/{server.token}/view/{ROOT_ID}",
            host=host,
        )
        assert st_prefix == 200


def test_preview_server_renders_session_dag_and_bridge_badge() -> None:
    root_path = CORPUS_DIR / f"interactive_visual_im_{ROOT_ID}.html"
    child_path = CORPUS_DIR / f"interactive_visual_im_{CHILD_A_ID}.html"
    parsed_root = parse_artifact_file(root_path)
    parsed_child = parse_artifact_file(child_path)

    now = datetime.now(UTC)
    bridge_text = (
        "Bridges maternal enmeshment from root to paternal protective buffering in the triad."
    )
    fu_stub = [
        FollowUpSuggestion(
            suggestion_id="fu_1",
            title="Father Triad Moderator",
            prompt="How does father presence interact with maternal parenting styles?",
            operator=FollowUpOperator.MODERATOR_EXPANSION,
            anchor_ids=["paternal_care_buffer"],
            target_topology=parsed_child.topology,
            rationale="Promotes paternal buffer caveat into second axis.",
            specific_domain_value=0.9,
            causal_anchor_strength=0.95,
            diagram_suitability=0.9,
            novelty_vs_visited=1.0,
            composite_score=0.92,
        ),
        FollowUpSuggestion(
            suggestion_id="fu_2",
            title="Phenotype Bifurcation",
            prompt="Compare grandiose and vulnerable narcissism in dating and work.",
            operator=FollowUpOperator.PHENOTYPE_BIFURCATION,
            anchor_ids=["grandiose_vs_vulnerable"],
            target_topology=parsed_root.topology,
            rationale="Maps Stage 3 masks into real-world arenas.",
            specific_domain_value=0.9,
            causal_anchor_strength=0.9,
            diagram_suitability=0.9,
            novelty_vs_visited=1.0,
            composite_score=0.90,
        ),
    ]

    root_node = ExplorationNode(
        node_id=ROOT_ID,
        parent_id=None,
        depth=0,
        input_kind=InputKind.ROOT_PROMPT,
        raw_user_input=parsed_root.prompt,
        canonical_prompt=parsed_root.prompt,
        answer_markdown=parsed_root.answer_markdown,
        answer_anatomy=parsed_root.answer_anatomy,
        diagram_meta=DiagramArtifactMeta(
            node_id=ROOT_ID,
            filename=parsed_root.filename,
            artifact_path=str(root_path),
            sha256=parsed_root.sha256,
            flavor=parsed_root.flavor,
            title=parsed_root.title,
            topology=parsed_root.topology,
            viewbox=parsed_root.viewbox,
            control_labels=parsed_root.control_labels,
            byte_size=parsed_root.byte_size,
        ),
        followups=fu_stub,
        created_at=now,
    )
    child_node = ExplorationNode(
        node_id=CHILD_A_ID,
        parent_id=ROOT_ID,
        depth=1,
        input_kind=InputKind.CUSTOM_FOLLOWUP,
        raw_user_input=parsed_child.prompt,
        canonical_prompt=parsed_child.prompt,
        relation_decision=RelationDecision(
            decision=RelationDecisionKind.ACCEPT_BRIDGED,
            scores=RelationScores(
                causal_continuity=0.68,
                mechanistic_framing=0.80,
                domain_integrity=0.85,
                scope_discipline=0.75,
                composite=0.76,
            ),
            operator=FollowUpOperator.MODERATOR_EXPANSION,
            matched_anchor_ids=["paternal_care_buffer"],
            bridge_statement=bridge_text,
        ),
        answer_markdown=parsed_child.answer_markdown,
        answer_anatomy=parsed_child.answer_anatomy,
        diagram_meta=DiagramArtifactMeta(
            node_id=CHILD_A_ID,
            filename=parsed_child.filename,
            artifact_path=str(child_path),
            sha256=parsed_child.sha256,
            flavor=parsed_child.flavor,
            title=parsed_child.title,
            topology=parsed_child.topology,
            viewbox=parsed_child.viewbox,
            control_labels=parsed_child.control_labels,
            byte_size=parsed_child.byte_size,
        ),
        followups=fu_stub,
        created_at=now,
    )
    session = ExplorationSession(
        session_id="1234567890abcdef",
        thematic_envelope=ThematicEnvelope(
            domain="Developmental Psychology",
            core_phenomenon="Narcissism etiology",
        ),
        root_node_id=ROOT_ID,
        cursor_node_id=CHILD_A_ID,
        state=SessionState.AWAIT_NEXT_ACTION,
        nodes={ROOT_ID: root_node, CHILD_A_ID: child_node},
        edges=[
            ExplorationEdge(
                source_id=ROOT_ID,
                target_id=CHILD_A_ID,
                operator=FollowUpOperator.MODERATOR_EXPANSION,
                matched_anchor_ids=["paternal_care_buffer"],
                bridge_statement=bridge_text,
                coherence_score=0.76,
            )
        ],
        created_at=now,
        updated_at=now,
    )

    with PreviewServer(port=0) as server:
        server.register_session(session)
        host = f"127.0.0.1:{server.port}"

        st_root, _, body_root = _http_get(server.port, f"/view/{ROOT_ID}", host=host)
        assert st_root == 200
        assert f'/view/{CHILD_A_ID}' in body_root.decode("utf-8")

        st_child, _, body_child = _http_get(server.port, f"/view/{CHILD_A_ID}", host=host)
        assert st_child == 200
        child_html = body_child.decode("utf-8")
        assert "CAUSAL BRIDGE" in child_html
        assert bridge_text in child_html
        assert f'/view/{ROOT_ID}' in child_html


def test_browser_launcher_guards_and_detached_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    allowed, reason, _ = can_open_browser(no_open=True, env={"DISPLAY": ":0"})
    assert not allowed
    assert "--no-open" in reason

    allowed_ci, reason_ci, _ = can_open_browser(env={"DISPLAY": ":0", "CI": "true"})
    assert not allowed_ci
    assert "CI" in reason_ci

    allowed_headless, reason_hl, _ = can_open_browser(env={})
    assert not allowed_headless
    assert "DISPLAY" in reason_hl

    allowed_ssh, reason_ssh, _ = can_open_browser(env={"SSH_CONNECTION": "1.2.3.4 22 5.6.7.8 22"})
    assert not allowed_ssh
    assert "SSH" in reason_ssh

    spawned: list[dict[str, Any]] = []

    def fake_popen(cmd: list[str], **kwargs: Any) -> object:
        spawned.append({"cmd": cmd, "kwargs": kwargs})
        return object()

    monkeypatch.setattr(
        "boom_drill.preview.browser.shutil.which",
        lambda name, path=None: "/usr/bin/xdg-open",
    )
    monkeypatch.setattr("boom_drill.preview.browser.subprocess.Popen", fake_popen)

    err_buf = io.StringIO()
    res = open_in_browser(
        "http://127.0.0.1:43210/view/aaf30a58e9e55b7c",
        env={"DISPLAY": ":0", "PATH": "/usr/bin"},
        stderr=err_buf,
    )
    assert res.opened is True
    assert "Preview URL: http://127.0.0.1:43210/view/aaf30a58e9e55b7c" in err_buf.getvalue()
    assert len(spawned) == 1
    assert spawned[0]["cmd"] == ["/usr/bin/xdg-open", "http://127.0.0.1:43210/view/aaf30a58e9e55b7c"]
    assert spawned[0]["kwargs"]["start_new_session"] is True
    assert spawned[0]["kwargs"]["close_fds"] is True
    assert spawned[0]["kwargs"]["stdin"] is subprocess.DEVNULL
    assert spawned[0]["kwargs"]["stdout"] is subprocess.DEVNULL
    assert spawned[0]["kwargs"]["stderr"] is subprocess.DEVNULL
