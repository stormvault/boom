"""Tests for AgyCliBackend command construction, stream-json immunity, cleanup, and health."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path

import pytest

from boom_drill.backends.agy_cli import (
    AgyCliBackend,
    build_lockdown_settings,
    build_model_flags,
    inline_json_schema,
)
from boom_drill.backends.base import (
    BackendConfig,
    BackendError,
    BackendTimeoutError,
    StructuredOutputError,
    WireGenerateNodeOutput,
    WireRelationGateOutput,
    WireSeedExpandOutput,
)
from boom_drill.models.domain import (
    DiagramTopology,
    SeedExpandRequest,
    ThinkingLevel,
)


def _write_fake_agy(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "fake_agy.py"
    script.write_text(f"#!/usr/bin/env python3\n{body}\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def _valid_seed_structured_output() -> dict[str, object]:
    return {
        "seed_word": "narcissism",
        "candidates": [
            {
                "rank": 1,
                "domain": "Developmental Psychology",
                "angle_title": "Maternal Pathways to Adult Male Narcissism",
                "canonical_prompt": (
                    "How do maternal relational patterns foster narcissism in men?"
                ),
                "interacting_variables": ["Overvaluation", "Coldness", "Enmeshment"],
                "recommended_topology": DiagramTopology.WEIGHTED_CAUSAL_DAG.value,
                "rationale": "Maps five maternal pathways into adult narcissistic defenses.",
            },
            {
                "rank": 2,
                "domain": "Developmental Psychology",
                "angle_title": "Mother x Father Family Triad",
                "canonical_prompt": (
                    "How do paternal stances interact with maternal styles in sons?"
                ),
                "interacting_variables": ["Mother Style", "Father Stance", "Buffer"],
                "recommended_topology": DiagramTopology.SYSTEMIC_INTERACTION_TRIAD.value,
                "rationale": "Models the 4x4 family interaction triad.",
            },
            {
                "rank": 3,
                "domain": "Personality Psychology",
                "angle_title": "Grandiose vs Vulnerable Bifurcation",
                "canonical_prompt": "How do grandiose and vulnerable narcissism diverge in adults?",
                "interacting_variables": ["Ego Threat", "Overt Armor", "Covert Collapse"],
                "recommended_topology": DiagramTopology.DUAL_BRANCH_BIFURCATION.value,
                "rationale": "Contrasts overt and covert reactions under shared ego threat.",
            },
        ],
    }


def test_build_model_flags_avoids_conflicting_effort() -> None:
    assert build_model_flags(None, ThinkingLevel.XHIGH) == ["--model", "gemini-4-neon-xhigh"]
    assert build_model_flags("gemini-4-neon-xhigh", ThinkingLevel.XHIGH) == [
        "--model",
        "gemini-4-neon-xhigh",
    ]
    # Suffixed slug never receives a conflicting --effort flag
    assert build_model_flags("gemini-4-neon-medium", ThinkingLevel.XHIGH) == [
        "--model",
        "gemini-4-neon-medium",
    ]
    # Base model slug receives --effort xhigh
    assert build_model_flags("gemini-4-neon", ThinkingLevel.XHIGH) == [
        "--model",
        "gemini-4-neon",
        "--effort",
        "xhigh",
    ]


def test_build_command_stream_json_and_large_prompt_fallback(tmp_path: Path) -> None:
    schema_path = tmp_path / "schema.json"
    backend = AgyCliBackend(BackendConfig(backend="agy"))
    argv, transport = backend.build_command(
        agy_bin="/usr/local/bin/agy",
        schema_path=schema_path,
        combined_prompt="Hello Neon",
    )

    assert transport == "stream_json"
    assert "-p" not in argv
    assert not any(arg.startswith("-p=") for arg in argv)
    assert "--model" in argv and "gemini-4-neon-xhigh" in argv
    assert "--input-format" in argv and "stream-json" in argv
    assert "--output-format" in argv
    assert "--json-schema" in argv and str(schema_path) in argv
    assert "--disable-slash-commands" in argv
    assert "--no-server" in argv
    assert "--settings" in argv
    settings_val = argv[argv.index("--settings") + 1]
    parsed_settings = json.loads(settings_val)
    assert parsed_settings["toolPermission"] == "strict"
    assert parsed_settings["permissions"]["deny"] == ["command(*)", "write_file(*)"]
    assert "unsandboxed(*)" not in parsed_settings["permissions"]["deny"]

    # print_json uses -p=<prompt> for small prompts, upgrades to stream_json >= 64 KiB
    print_backend = AgyCliBackend(
        BackendConfig(backend="agy", agy_transport="print_json", timeout_seconds=900.0)
    )
    small_argv, small_mode = print_backend.build_command(
        agy_bin="/usr/local/bin/agy",
        schema_path=schema_path,
        combined_prompt="-leading-dash prompt",
    )
    assert small_mode == "print_json"
    assert "-p=-leading-dash prompt" in small_argv
    assert "--print-timeout" in small_argv and "900s" in small_argv

    big_argv, big_mode = print_backend.build_command(
        agy_bin="/usr/local/bin/agy",
        schema_path=schema_path,
        combined_prompt="x" * 70_000,
    )
    assert big_mode == "stream_json"
    assert "--input-format" in big_argv

    assert json.loads(build_lockdown_settings(allow_tools=True)) == {
        "disableSlashCommands": True
    }


@pytest.mark.parametrize(
    "wire_model",
    [WireSeedExpandOutput, WireRelationGateOutput, WireGenerateNodeOutput],
)
def test_inline_json_schema_strips_all_defs_and_refs(wire_model: type) -> None:
    raw = wire_model.model_json_schema()
    assert "$defs" in raw
    inlined = inline_json_schema(raw)
    serialized = json.dumps(inlined)
    assert '"$defs"' not in serialized
    assert '"$ref"' not in serialized
    assert inlined["type"] == "object"
    assert "properties" in inlined


def test_stream_json_extracts_structured_output_immune_to_plugin_footer(tmp_path: Path) -> None:
    structured = _valid_seed_structured_output()
    fake_agy = _write_fake_agy(
        tmp_path,
        f"""
import json, pathlib, sys

schema_idx = sys.argv.index("--json-schema") + 1
schema_text = pathlib.Path(sys.argv[schema_idx]).read_text(encoding="utf-8")
assert '"$defs"' not in schema_text
assert '"$ref"' not in schema_text

line = sys.stdin.readline()
event = json.loads(line)
assert event["event"] == "user"
assert "narcissism" in event["message"]["content"]

init_ev = json.dumps(
    {{"event": "init", "conversation_id": "conv-1", "init": {{"model": "gemini-4-neon-xhigh"}}}}
)
step_ev = json.dumps(
    {{"event": "step_update", "step_update": {{"step_index": 1, "state": "ACTIVE"}}}}
)
print(init_ev, flush=True)
print(step_ev, flush=True)
footer = (
    "Here is prose.\\n"
    "[START authenticated-activities-operations-report]\\n"
    "noise\\n"
    "[END authenticated-activities-operations-report]"
)
result_envelope = {{
    "conversation_id": "conv-1",
    "status": "SUCCESS",
    "response": footer,
    "structured_output": {json.dumps(structured)},
    "duration_seconds": 2.4,
    "usage": {{
        "input_tokens": 500,
        "output_tokens": 300,
        "thinking_tokens": 180,
        "cache_read_tokens": 100
    }}
}}
print(json.dumps({{"event": "result", "result": result_envelope}}), flush=True)
""",
    )

    progress_events: list[dict[str, object]] = []
    backend = AgyCliBackend(
        BackendConfig(backend="agy", agy_bin=str(fake_agy), timeout_seconds=15.0),
        progress_callback=progress_events.append,
    )

    resp = asyncio.run(backend.expand_seed(SeedExpandRequest(seed_word="narcissism")))
    assert resp.seed_word == "narcissism"
    assert len(resp.candidates) == 3
    assert resp.usage is not None
    assert resp.usage.thinking_tokens == 180
    assert resp.usage.cache_read_tokens == 100
    assert len(progress_events) == 1
    assert progress_events[0]["event"] == "step_update"


def test_missing_structured_output_raises_structured_output_error(tmp_path: Path) -> None:
    fake_agy = _write_fake_agy(
        tmp_path,
        """
import json, sys
_ = sys.stdin.readline()
print(json.dumps({
    "event": "result",
    "result": {
        "status": "SUCCESS",
        "response": (
            '{"seed_word": "narcissism"} '
            "[START authenticated-activities-operations-report]"
        ),
    }
}), flush=True)
""",
    )
    backend = AgyCliBackend(
        BackendConfig(backend="agy", agy_bin=str(fake_agy), timeout_seconds=10.0)
    )
    with pytest.raises(StructuredOutputError, match="plugin footers"):
        asyncio.run(backend.expand_seed(SeedExpandRequest(seed_word="narcissism")))


def test_error_status_raises_backend_error(tmp_path: Path) -> None:
    fake_agy = _write_fake_agy(
        tmp_path,
        """
import json, sys
_ = sys.stdin.readline()
print(json.dumps({
    "event": "result",
    "result": {"status": "ERROR", "error": "quota exceeded"}
}), flush=True)
""",
    )
    backend = AgyCliBackend(
        BackendConfig(backend="agy", agy_bin=str(fake_agy), timeout_seconds=10.0)
    )
    with pytest.raises(BackendError, match="quota exceeded"):
        asyncio.run(backend.expand_seed(SeedExpandRequest(seed_word="narcissism")))


def test_timeout_kills_stubborn_process_group_cleanly(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    fake_agy = _write_fake_agy(
        tmp_path,
        f"""
import os, signal, time
signal.signal(signal.SIGINT, signal.SIG_IGN)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open({str(pid_file)!r}, "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
time.sleep(30)
""",
    )

    backend = AgyCliBackend(
        BackendConfig(backend="agy", agy_bin=str(fake_agy), timeout_seconds=0.35),
        sigint_grace=0.1,
        sigterm_grace=0.1,
    )
    with pytest.raises(BackendTimeoutError):
        asyncio.run(backend.expand_seed(SeedExpandRequest(seed_word="narcissism")))

    assert pid_file.exists()
    pid = int(pid_file.read_text(encoding="utf-8").strip())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_check_health_parses_login_status_and_usage_json(tmp_path: Path) -> None:
    fake_agy = _write_fake_agy(
        tmp_path,
        """
import json, sys
args = sys.argv[1:]
if args == ["--version"]:
    print("agy 1.6.2")
elif args == ["login", "--status"]:
    print("Signed in as tester@example.com (Google OAuth).")
elif args == ["usage", "--json"]:
    print(json.dumps({"command": {"data": {"groups": [{"name": "Gemini Models"}]}}}))
else:
    sys.exit(1)
""",
    )

    backend = AgyCliBackend(BackendConfig(backend="agy", agy_bin=str(fake_agy)))
    health = asyncio.run(backend.check_health())
    assert health.available is True
    assert health.version == "agy 1.6.2"
    assert "Google OAuth" in health.auth_status
    assert "usage" in health.details
    assert health.model == "gemini-4-neon-xhigh"
