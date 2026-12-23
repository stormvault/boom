"""Gemini 4 Neon (XHIGH) multi-driver backend plugin exports."""

from __future__ import annotations

from boom_drill.backends.agy_cli import AgyCliBackend
from boom_drill.backends.antigravity_sdk import AntigravitySdkBackend
from boom_drill.backends.base import (
    ArtifactValidationError,
    BackendConfig,
    BackendError,
    BackendHealth,
    BackendRegistry,
    BackendTimeoutError,
    BackendUnavailableError,
    BackendVersionError,
    BaseNeonBackend,
    BoomDrillError,
    FollowUpCardinalityError,
    NeonBackend,
    ProgressCallback,
    StructuredOutputError,
    auto_select_backend,
)
from boom_drill.backends.genai_api import GenAIBackend
from boom_drill.backends.mock import MockBackend
from boom_drill.backends.replay import ReplayBackend

__all__ = [
    "AgyCliBackend",
    "AntigravitySdkBackend",
    "ArtifactValidationError",
    "BackendConfig",
    "BackendError",
    "BackendHealth",
    "BackendRegistry",
    "BackendTimeoutError",
    "BackendUnavailableError",
    "BackendVersionError",
    "BaseNeonBackend",
    "BoomDrillError",
    "FollowUpCardinalityError",
    "GenAIBackend",
    "MockBackend",
    "NeonBackend",
    "ProgressCallback",
    "ReplayBackend",
    "StructuredOutputError",
    "auto_select_backend",
]
