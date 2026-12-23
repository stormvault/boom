"""Full offline End-to-End replay walkthrough exercising boom-drill CLI, DAG, Gate & Preview."""

from __future__ import annotations

import http.client
import json
from pathlib import Path

from typer.testing import CliRunner

from boom_drill.cli.app import app
from boom_drill.models.domain import ExplorationSession
from boom_drill.preview.server import PreviewServer
from boom_drill.session.store import SessionStore

CORPUS_DIR = Path("/home/self/git/boom/psychology")
ROOT_ID = "aaf30a58e9e55b7c"
CHILD_A_ID = "c6a462a14546fbbd"
CHILD_B_ID = "357e7709832db0ea"

runner = CliRunner()


def _isolated_xdg_env(tmp_path: Path) -> dict[str, str]:
    return {
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "NO_COLOR": "1",
        "CI": "true",
    }


def test_e2e_offline_replay_drill_full_walkthrough(tmp_path: Path) -> None:
    """Exercise the entire psychology lineage + Relation Gate acceptance/rejection via CLI."""
    env = _isolated_xdg_env(tmp_path)
    out_dir = tmp_path / "out"

    # Scripted interactive session:
    # 1. Seed "narcissism" -> choose Rank 1 -> generates root aaf30a58e9e55b7c
    # 2. Choose [1] -> drills into Child A (c6a462a14546fbbd: Father triad)
    # 3. Choose [t] -> backtrack to root (aaf30a58e9e55b7c)
    # 4. Choose [2] -> drills into Child B (357e7709832db0ea: Grandiose vs. Vulnerable)
    # 5. Choose [c] -> DOMAIN_JUMP (Linux namespaces) -> REJECT, cursor unchanged
    # 6. Choose [c] -> SURFACE_LEXICAL_DRIFT (negotiate promotion) -> REJECT, cursor unchanged
    # 7. Choose [c] -> NON_MECHANISTIC_OR_TRIVIA (10 celebrities) -> REJECT, cursor unchanged
    # 8. Choose [c] -> SCOPE_EXPLOSION (entire DSM-5 history) -> REJECT, cursor unchanged
    # 9. Choose [c] -> ACCEPT_BRIDGED (interventions dismantling false self) -> portable_v1
    # 10. Choose [p] -> starts preview server (--no-open / CI safe) and prints URL to stderr
    # 11. Choose [q] -> exits cleanly and prints pure JSON session to stdout
    scripted_inputs = "\n".join(
        [
            "1",
            "1",
            "t",
            ROOT_ID,
            "2",
            "c",
            "Explain how Linux namespaces isolate container processes.",
            "c",
            "What are the best negotiation tactics to win a corporate workplace promotion?",
            "c",
            "List 10 famous historical figures or celebrities who were narcissists.",
            "c",
            (
                "Summarize the entire history of clinical psychology and every "
                "DSM-5 personality disorder."
            ),
            "c",
            (
                "Which therapeutic interventions dismantle the false self forged under "
                "maternal conditional regard?"
            ),
            "p",
            "q",
        ]
    ) + "\n"

    res = runner.invoke(
        app,
        [
            "drill",
            "narcissism",
            "--backend",
            "replay",
            "--corpus-dir",
            str(CORPUS_DIR),
            "--out-dir",
            str(out_dir),
            "--no-open",
            "--json",
        ],
        input=scripted_inputs,
        env=env,
    )
    assert res.exit_code == 0, f"stderr:\n{res.stderr}\nstdout:\n{res.stdout}"

    # Verify stderr showed seed expansion, rejections, bridge badge, and preview URL
    assert "Single-Word Seed Expansion" in res.stderr
    assert "DOMAIN_JUMP" in res.stderr
    assert "SURFACE_LEXICAL_DRIFT" in res.stderr
    assert "NON_MECHANISTIC_OR_TRIVIA" in res.stderr
    assert "SCOPE_EXPLOSION" in res.stderr
    assert "ACCEPT_BRIDGED" in res.stderr
    assert "Preview URL: http://127.0.0.1:" in res.stderr

    # Verify stdout is 100% pure JSON with zero interactive UI contamination
    session_dict = json.loads(res.stdout)
    session = ExplorationSession.model_validate(session_dict)

    assert session.root_node_id == ROOT_ID
    assert ROOT_ID in session.nodes
    assert CHILD_A_ID in session.nodes
    assert CHILD_B_ID in session.nodes
    # Root + Child A + Child B + Bridged portable_v1 node = 4 nodes total
    assert len(session.nodes) == 4
    assert len(session.edges) == 3

    # Verify Root had strictly 3 follow-ups and Child A & Child B are both direct children of Root
    root_node = session.nodes[ROOT_ID]
    assert len(root_node.followups) == 3
    assert session.nodes[CHILD_A_ID].parent_id == ROOT_ID
    assert session.nodes[CHILD_B_ID].parent_id == ROOT_ID

    # Verify all 4 rejected prompts were audited on Child B without moving cursor or polluting DAG
    child_b = session.nodes[CHILD_B_ID]
    rejected_codes = [
        attempt.rejection.rejection_code.value for attempt in child_b.rejected_attempts
    ]
    assert rejected_codes == [
        "domain_jump",
        "surface_lexical_drift",
        "non_mechanistic_or_trivia",
        "scope_explosion",
    ]

    # Verify the newly generated bridged node is a valid portable_v1 HTML artifact
    bridged_id = session.cursor_node_id
    assert bridged_id is not None
    assert bridged_id not in {ROOT_ID, CHILD_A_ID, CHILD_B_ID}
    bridged_node = session.nodes[bridged_id]
    assert bridged_node.parent_id == CHILD_B_ID
    assert bridged_node.diagram_meta.flavor.value == "portable_v1"
    assert bridged_node.relation_decision is not None
    assert bridged_node.relation_decision.decision.value == "accept_bridged"
    assert bridged_node.relation_decision.bridge_statement
    assert 2 <= len(bridged_node.followups) <= 3

    generated_html_path = Path(bridged_node.diagram_meta.artifact_path)
    assert generated_html_path.is_file()

    # Validate the generated portable_v1 artifact via `boom inspect --strict --json`
    inspect_res = runner.invoke(
        app,
        ["inspect", str(generated_html_path), "--strict", "--json"],
        env=env,
    )
    assert inspect_res.exit_code == 0, (
        f"stderr:\n{inspect_res.stderr}\nstdout:\n{inspect_res.stdout}"
    )
    inspect_data = json.loads(inspect_res.stdout)
    assert inspect_data["flavor"] == "portable_v1"
    assert inspect_data["passed"] is True
    assert inspect_data["strict_passed"] is True

    # Verify the persisted session reloads cleanly from SessionStore and renders in PreviewServer
    store = SessionStore(
        state_dir=tmp_path / "state" / "boom-drill",
        data_dir=tmp_path / "data" / "boom-drill",
    )
    reloaded = store.load(session.session_id)
    assert reloaded.cursor_node_id == bridged_id

    with PreviewServer(port=0) as server:
        server.register_session(reloaded)
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        try:
            conn.request(
                "GET",
                f"/view/{bridged_id}",
                headers={"Host": f"127.0.0.1:{server.port}"},
            )
            resp = conn.getresponse()
            body = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "CAUSAL BRIDGE" in body
            assert f'src="/raw/{bridged_id}"' in body
            assert f"/view/{CHILD_B_ID}" in body
        finally:
            conn.close()


def test_e2e_drill_resume_and_auto_expand(tmp_path: Path) -> None:
    """Verify --auto-expand on single-word seed and --resume persistence across invocations."""
    env = _isolated_xdg_env(tmp_path)

    first = runner.invoke(
        app,
        [
            "drill",
            "narcissism",
            "--backend",
            "replay",
            "--corpus-dir",
            str(CORPUS_DIR),
            "--auto-expand",
            "--json",
        ],
        input="q\n",
        env=env,
    )
    assert first.exit_code == 0, first.stderr
    first_session = json.loads(first.stdout)
    assert first_session["root_node_id"] == ROOT_ID
    session_id = first_session["session_id"]

    resumed = runner.invoke(
        app,
        [
            "drill",
            "--resume",
            session_id,
            "--backend",
            "replay",
            "--corpus-dir",
            str(CORPUS_DIR),
            "--max-depth",
            "1",
            "--json",
        ],
        input="1\n",
        env=env,
    )
    assert resumed.exit_code == 0, resumed.stderr
    resumed_session = json.loads(resumed.stdout)
    assert resumed_session["session_id"] == session_id
    assert resumed_session["cursor_node_id"] == CHILD_A_ID
    assert len(resumed_session["nodes"]) == 2
