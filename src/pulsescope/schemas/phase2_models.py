"""Phase 2 (Layer 3 Offline Cognitive & Flight Report) Pydantic v2 contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from pulsescope.schemas.common import ClearanceStatus, DiagnosticEvent
from pulsescope.schemas.phase1_models import (
    DeadAirSpan,
    InputMeta,
    Layer1Report,
    Layer2Report,
    RuntimeTelemetry,
)

ContentArchetype = Literal[
    "TALKING_HEAD_STORY",
    "FAST_EDUTAINMENT",
    "VISUAL_MONTAGE_DEMO",
    "CAPCUT_TEXT_SLIDESHOW",
]
ExpressivenessLabel = Literal["MONOTONE", "NEUTRAL", "EXPRESSIVE", "NON_SPEECH"]
LoadBand = Literal["OPTIMAL", "ELEVATED", "OVERLOAD"]
AlgorithmicVerdict = Literal[
    "CLEARED_FOR_EXPANSION",
    "BORDERLINE_SEED_TEST",
    "HIGH_200_VIEW_STALL_RISK",
]


class WordToken(BaseModel):
    word: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class ASRReport(BaseModel):
    engine: str
    is_speech_driven: bool
    detected_language: str = "en"
    word_count: int = Field(ge=0)
    speech_coverage_ratio: float = Field(ge=0.0, le=1.0)
    mean_wpm: float = Field(ge=0.0)
    speech_onset_sec: float | None = None
    transcript_text: str = ""
    words: list[WordToken] = Field(default_factory=list)

    @property
    def is_non_speech(self) -> bool:
        """True when clip has no meaningful spoken dialogue (music-only / B-roll)."""
        return (not self.is_speech_driven) or (self.speech_coverage_ratio < 0.12)


class ProsodyReport(BaseModel):
    voiced_frame_ratio: float = Field(ge=0.0, le=1.0)
    median_f0_hz: float | None = None
    pitch_std_semitones: float = Field(ge=0.0)
    prosody_score: float = Field(ge=0.0, le=100.0)
    expressiveness_label: ExpressivenessLabel
    rhetorical_pauses: list[DeadAirSpan] = Field(default_factory=list)


class CognitiveWindow(BaseModel):
    sec: int = Field(ge=0)
    wpm: float = Field(ge=0.0)
    words_on_screen: int = Field(ge=0)
    new_ocr_wps: float = Field(ge=0.0)
    asr_ocr_sync: float = Field(ge=0.0, le=1.0)
    cli_score: float = Field(ge=0.0, le=100.0)
    load_band: LoadBand


class CognitiveLoadReport(BaseModel):
    mean_cli: float = Field(ge=0.0, le=100.0)
    peak_cli: float = Field(ge=0.0, le=100.0)
    overload_seconds: int = Field(ge=0)
    max_words_on_screen: int = Field(ge=0)
    mean_asr_ocr_sync: float = Field(ge=0.0, le=1.0)
    windows_1s: list[CognitiveWindow] = Field(default_factory=list)


class OpenLoopSpan(BaseModel):
    loop_type: str
    trigger_phrase: str
    opened_at_sec: float = Field(ge=0.0)
    capcut_tc_in: str
    resolved_at_sec: float | None = None


class NarrativeReport(BaseModel):
    cohort_status: ClearanceStatus
    cohort_score: int = Field(ge=0, le=100)
    inferred_3s_cohort_topics: list[str] = Field(default_factory=list)
    domain_token_count_0_5s: int = Field(ge=0)
    hook_score: float = Field(ge=0.0, le=100.0)
    hook_patterns_matched: list[str] = Field(default_factory=list)
    throat_clearing_detected: bool = False
    escalation_score: float = Field(ge=0.0, le=100.0)
    pivot_timestamps: list[float] = Field(default_factory=list)
    open_loops: list[OpenLoopSpan] = Field(default_factory=list)
    premature_payoff_detected: bool = False
    share_triggers: list[str] = Field(default_factory=list)
    save_triggers: list[str] = Field(default_factory=list)


class Layer3Report(BaseModel):
    asr: ASRReport
    prosody: ProsodyReport
    cognitive_load: CognitiveLoadReport
    narrative: NarrativeReport


class ClearanceBadge(BaseModel):
    status: ClearanceStatus
    score: int = Field(ge=0, le=100)
    summary: str


class RetentionRiskPoint(BaseModel):
    sec: int = Field(ge=0)
    capcut_tc: str
    risk_score: float = Field(ge=0.0, le=100.0)
    dominant_factor: str


class SaccadicCutJump(BaseModel):
    time_sec: float = Field(ge=0.0)
    capcut_tc: str
    jump_height_pct: float = Field(ge=0.0)
    from_centroid: tuple[float, float]
    to_centroid: tuple[float, float]


class SurvivalCurvePoint(BaseModel):
    sec: int = Field(ge=0)
    capcut_tc: str
    survival_pct: float = Field(ge=0.0, le=100.0)
    hazard_rate: float = Field(ge=0.0, le=1.0)
    d_kl_surprise: float = Field(ge=0.0)
    gaze_entropy: float = Field(ge=0.0, le=1.0)
    gaze_cx: float = Field(ge=0.0, le=1.0)
    gaze_cy: float = Field(ge=0.0, le=1.0)


class PsychophysicsReport(BaseModel):
    mean_gaze_entropy: float = Field(ge=0.0, le=1.0)
    gaze_lock_score: float = Field(ge=0.0, le=100.0)
    saccadic_jumps: list[SaccadicCutJump] = Field(default_factory=list)
    mean_d_kl_surprise: float = Field(ge=0.0)
    habituation_decay_seconds: int = Field(ge=0)
    av_mutual_corr_rho: float = Field(ge=-1.0, le=1.0)
    av_optimal_lag_ms: int = 0
    av_coherence_score: float = Field(ge=0.0, le=100.0)
    bits_per_pixel: float = Field(ge=0.0)
    temporal_micro_entropy: float = Field(ge=0.0)
    originality_score: float = Field(ge=0.0, le=100.0)
    thumbstop_3s_pct: float = Field(ge=0.0, le=100.0)
    predicted_apv_pct: float = Field(ge=0.0, le=120.0)
    required_apv_pct: float = Field(ge=0.0, le=100.0)
    apv_margin_pct: float
    dropoff_cliff_sec: int = Field(ge=0)
    dropoff_cliff_tc: str
    dropoff_cliff_drop_pct: float = Field(ge=0.0)
    dropoff_cliff_reason: str
    algorithmic_verdict: AlgorithmicVerdict
    verdict_gap_summary: str
    plain_verdict_summary: str = ""
    ghosting_risk_flags: list[str] = Field(default_factory=list)
    survival_curve_1s: list[SurvivalCurvePoint] = Field(default_factory=list)


class FlightReportJSON(BaseModel):
    schema_version: str = "2.1.0-offline"
    input_meta: InputMeta
    content_archetype: ContentArchetype
    hygiene_clearance: ClearanceBadge
    cohort_clearance: ClearanceBadge
    retention_clearance: ClearanceBadge
    layer1_hygiene: Layer1Report
    layer2_sensory: Layer2Report
    layer3_cognitive: Layer3Report
    layer4_psychophysics: PsychophysicsReport
    retention_risk_curve_1s: list[RetentionRiskPoint] = Field(default_factory=list)
    diagnostics: list[DiagnosticEvent] = Field(default_factory=list)
    runtime_telemetry: RuntimeTelemetry
