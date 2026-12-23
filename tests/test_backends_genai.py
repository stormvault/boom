"""Tests for GenAIBackend, AntigravitySdkBackend version guard, and BackendRegistry."""

from __future__ import annotations

import asyncio
import json
import types as pytypes
import warnings
from typing import Any

import pytest
from pydantic import SecretStr

from boom_drill.backends.antigravity_sdk import (
    AntigravitySdkBackend,
    check_antigravity_sdk_version,
    parse_version_tuple,
)
from boom_drill.backends.base import (
    BackendConfig,
    BackendError,
    BackendRegistry,
    BackendVersionError,
)
from boom_drill.backends.genai_api import (
    FORBIDDEN_NEON_PARAMS,
    GenAIBackend,
    assert_neon_payload_clean,
)
from boom_drill.models.domain import (
    DiagramTopology,
    SeedExpandRequest,
    ThinkingLevel,
)


def _seed_json_text() -> str:
    return json.dumps(
        {
            "seed_word": "narcissism",
            "candidates": [
                {
                    "rank": 1,
                    "domain": "Developmental Psychology",
                    "angle_title": "Maternal Pathways to Adult Male Narcissism",
                    "canonical_prompt": "How do maternal patterns foster narcissism in men?",
                    "interacting_variables": ["Overvaluation", "Coldness", "Enmeshment"],
                    "recommended_topology": DiagramTopology.WEIGHTED_CAUSAL_DAG.value,
                    "rationale": "Maps five maternal pathways into adult outcomes.",
                },
                {
                    "rank": 2,
                    "domain": "Developmental Psychology",
                    "angle_title": "Mother x Father Family Triad",
                    "canonical_prompt": "How do paternal stances moderate maternal pathways?",
                    "interacting_variables": ["Mother", "Father", "Son"],
                    "recommended_topology": DiagramTopology.SYSTEMIC_INTERACTION_TRIAD.value,
                    "rationale": "Captures two-parent systemic interaction.",
                },
                {
                    "rank": 3,
                    "domain": "Personality Psychology",
                    "angle_title": "Grandiose vs Vulnerable Bifurcation",
                    "canonical_prompt": "How do grandiose and vulnerable narcissism diverge?",
                    "interacting_variables": ["Trigger", "Overt", "Covert"],
                    "recommended_topology": DiagramTopology.DUAL_BRANCH_BIFURCATION.value,
                    "rationale": "Compares dual adult phenotypes across arenas.",
                },
            ],
        }
    )


class _FakeInteractionsAPI:
    def __init__(self, *, poll_steps: int = 0) -> None:
        self.create_calls: list[dict[str, Any]] = []
        self.get_calls: list[str] = []
        self.poll_steps = poll_steps
        self._polls_done = 0

    def create(self, **kwargs: Any) -> Any:
        self.create_calls.append(kwargs)
        if kwargs.get("background") and self.poll_steps > 0:
            return pytypes.SimpleNamespace(id="int_bg_123", status="in_progress", outputs=[])
        return pytypes.SimpleNamespace(
            id="int_sync_1",
            status="completed",
            outputs=[
                pytypes.SimpleNamespace(type="thought", text="Thinking deeply..."),
                pytypes.SimpleNamespace(type="text", text=_seed_json_text()),
            ],
            usage=pytypes.SimpleNamespace(
                total_input_tokens=400,
                total_output_tokens=250,
                total_thought_tokens=160,
                total_cached_tokens=50,
            ),
        )

    def get(self, *, id: str) -> Any:
        self.get_calls.append(id)
        self._polls_done += 1
        if self._polls_done < self.poll_steps:
            return pytypes.SimpleNamespace(id=id, status="running", outputs=[])
        return pytypes.SimpleNamespace(
            id=id,
            status="completed",
            outputs=[pytypes.SimpleNamespace(type="text", text=_seed_json_text())],
            usage=pytypes.SimpleNamespace(
                total_input_tokens=600,
                total_output_tokens=320,
                total_thought_tokens=240,
                total_cached_tokens=0,
            ),
        )


class _FakeModelsAPI:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, *, model: str, contents: Any, config: Any) -> Any:
        self.calls.append({"model": model, "contents": contents, "config": config})
        return pytypes.SimpleNamespace(
            text=_seed_json_text(),
            usage_metadata=pytypes.SimpleNamespace(
                prompt_token_count=350,
                candidates_token_count=220,
                thoughts_token_count=140,
                cached_content_token_count=25,
            ),
        )


def test_assert_neon_payload_clean_blocks_forbidden_params_and_minimal() -> None:
    for param in FORBIDDEN_NEON_PARAMS:
        with pytest.raises(BackendError, match=param):
            assert_neon_payload_clean({"model": "gemini-4-neon", param: 0.5})

    with pytest.raises(BackendError, match="minimal"):
        assert_neon_payload_clean({"generation_config": {"thinking_level": "minimal"}})


def test_genai_interactions_mode_payload_and_background_polling() -> None:
    interactions = _FakeInteractionsAPI(poll_steps=2)
    fake_client = pytypes.SimpleNamespace(interactions=interactions, models=_FakeModelsAPI())
    poll_events: list[dict[str, Any]] = []

    cfg = BackendConfig(
        backend="genai",
        genai_api_mode="interactions",
        thinking_level=ThinkingLevel.XHIGH,
        timeout_seconds=900.0,
        max_output_tokens=65536,
        background_decode=True,
        background_poll_interval=0.01,
        background_max_poll_interval=0.02,
    )
    backend = GenAIBackend(config=cfg, client=fake_client, progress_callback=poll_events.append)
    assert backend.http_timeout_ms == 900_000

    resp = asyncio.run(backend.expand_seed(SeedExpandRequest(seed_word="narcissism")))
    assert len(resp.candidates) == 3
    assert resp.usage is not None
    assert resp.usage.thinking_tokens == 240
    assert len(interactions.create_calls) == 1
    assert interactions.get_calls == ["int_bg_123", "int_bg_123"]
    assert len(poll_events) == 2

    sent = interactions.create_calls[0]
    assert sent["model"] == "gemini-4-neon"
    assert sent["background"] is True
    assert sent["generation_config"] == {
        "thinking_level": "xhigh",
        "thinking_summaries": "auto",
        "max_output_tokens": 65536,
    }
    for forbidden in FORBIDDEN_NEON_PARAMS:
        assert forbidden not in sent
        assert forbidden not in sent["generation_config"]


def test_genai_generate_content_mode_version_aware_xhigh_zero_warnings() -> None:
    pytest.importorskip("google.genai")
    models_api = _FakeModelsAPI()
    fake_client = pytypes.SimpleNamespace(interactions=_FakeInteractionsAPI(), models=models_api)

    cfg = BackendConfig(
        backend="genai",
        genai_api_mode="generate_content",
        thinking_level=ThinkingLevel.XHIGH,
        max_output_tokens=65536,
    )
    backend = GenAIBackend(config=cfg, client=fake_client)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        resp = asyncio.run(backend.expand_seed(SeedExpandRequest(seed_word="narcissism")))

    xhigh_warnings = [w for w in caught if "XHIGH is not a valid ThinkingLevel" in str(w.message)]
    assert xhigh_warnings == []
    assert len(resp.candidates) == 3
    assert len(models_api.calls) == 1
    call = models_api.calls[0]
    assert call["model"] == "gemini-4-neon"
    gen_cfg = call["config"]
    dumped = gen_cfg.model_dump(exclude_none=True)
    for forbidden in FORBIDDEN_NEON_PARAMS:
        assert forbidden not in dumped
    assert dumped["response_mime_type"] == "application/json"
    assert "response_json_schema" in dumped


def test_genai_client_sets_900000_ms_http_options(monkeypatch: pytest.MonkeyPatch) -> None:
    google_genai = pytest.importorskip("google.genai")
    captured: dict[str, Any] = {}

    class _SpyClient:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    monkeypatch.setattr(google_genai, "Client", _SpyClient)
    backend = GenAIBackend(
        config=BackendConfig(
            backend="genai",
            timeout_seconds=900.0,
            api_key=SecretStr("AIza-fake-test-key"),
        )
    )
    _ = backend._get_client()
    assert captured["http_options"].timeout == 900_000


def test_antigravity_sdk_version_guard_blocks_0_1_22_and_allows_0_1_24() -> None:
    assert parse_version_tuple("0.1.22") == (0, 1, 22)
    assert parse_version_tuple("0.1.24") == (0, 1, 24)

    with pytest.raises(BackendVersionError) as exc_info:
        AntigravitySdkBackend(version_override="0.1.22")

    msg = str(exc_info.value)
    assert "0.1.22" in msg
    assert "0.1.24" in msg
    assert "extra_high" in msg
    assert "xhigh" in msg

    assert check_antigravity_sdk_version(version_override="0.1.24") == "0.1.24"
    sdk_ok = AntigravitySdkBackend(version_override="0.1.24")
    assert sdk_ok.name == "antigravity-sdk"

    sdk_blocked = AntigravitySdkBackend(
        version_override="0.1.22",
        skip_startup_version_check=True,
    )
    health = asyncio.run(sdk_blocked.check_health())
    assert health.available is False
    assert health.auth_status == "version_guard_blocked"
    assert health.error is not None and "extra_high" in health.error


def test_backend_registry_lists_all_builtins() -> None:
    reg = BackendRegistry(load_entry_points=False)
    assert reg.list_backends() == ["agy", "antigravity-sdk", "genai", "mock", "replay"]
    mock_driver = reg.create("mock")
    assert mock_driver.name == "mock"
