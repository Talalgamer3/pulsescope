"""Shared schema primitives across Phase 1, Phase 2, and exporters."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Severity = Literal["CRITICAL", "HIGH", "WARN", "MEDIUM", "INFO"]
ClearanceStatus = Literal["PASS", "WARN", "FAIL"]
PlatformPreset = Literal["tiktok", "reels", "shorts", "universal_capcut"]
LayerName = Literal[
    "layer1_hygiene",
    "layer2_sensory",
    "layer3_cognitive",
    "layer4_psychophysics",
]
BoundingBoxNorm = tuple[float, float, float, float]


class DiagnosticEvent(BaseModel):
    """Single actionable timestamped issue with CapCut-native playhead recipe."""

    code: str
    layer: LayerName
    severity: Severity
    title: str
    detail: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    capcut_tc_in: str
    capcut_tc_out: str
    capcut_action_recipe: str
    metrics: dict[str, Any] = Field(default_factory=dict)
