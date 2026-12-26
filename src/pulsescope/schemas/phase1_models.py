"""Phase 1 (Layer 1 & Layer 2) Pydantic v2 output contracts."""

from __future__ import annotations

from pydantic import BaseModel, Field

from pulsescope.schemas.common import (
    BoundingBoxNorm,
    ClearanceStatus,
    DiagnosticEvent,
    PlatformPreset,
)


class InputMeta(BaseModel):
    filename: str
    duration_sec: float = Field(ge=0.0)
    width: int = Field(ge=0)
    height: int = Field(ge=0)
    fps: float = Field(gt=0.0)
    is_vfr: bool
    codec: str
    color_primaries: str
    color_transfer: str
    bitrate_mbps: float = Field(ge=0.0)
    platform_preset: PlatformPreset = "universal_capcut"


class AudioMetrics(BaseModel):
    has_audio: bool
    integrated_lufs: float | None = None
    true_peak_dbtp: float | None = None
    lra_lu: float | None = None
    speech_to_bgm_snr_db: float | None = None


class SafeZoneSummary(BaseModel):
    preset: PlatformPreset
    caption_collision_count: int = Field(ge=0)
    face_collision_count: int = Field(ge=0)
    capcut_end_slate_detected: bool
    watermark_detected: bool
    internal_letterbox_detected: bool = False
    trailing_defect_sec: float = Field(ge=0.0)
    loop_continuity_score: float = Field(ge=0.0, le=100.0)
    face_presence_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    ocr_coverage_ratio: float = Field(default=0.0, ge=0.0, le=1.0)


class OCRFrameObservation(BaseModel):
    time_sec: float = Field(ge=0.0)
    text: str
    word_count: int = Field(ge=0)
    bbox_norm: BoundingBoxNorm
    in_safe_zone: bool


class Layer1Report(BaseModel):
    status: ClearanceStatus
    score: int = Field(ge=0, le=100)
    audio_metrics: AudioMetrics
    safezone_summary: SafeZoneSummary
    ocr_timeline: list[OCRFrameObservation] = Field(default_factory=list)
    face_timeline: list[tuple[float, BoundingBoxNorm]] = Field(default_factory=list, exclude=True)


class ShotCut(BaseModel):
    time_sec: float = Field(ge=0.0)
    capcut_tc: str
    strength: float = Field(ge=0.0)
    audio_synced: bool = False


class DeadAirSpan(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    duration_sec: float = Field(ge=0.0)
    capcut_tc_in: str
    capcut_tc_out: str
    is_intro: bool = False


class SensoryTimeseriesPoint(BaseModel):
    sec: int = Field(ge=0)
    subject_motion: float = Field(ge=0.0)
    camera_shake: float = Field(ge=0.0)
    controlled_zoom: float = Field(ge=0.0)
    cut_count: int = Field(ge=0)
    rms_dbfs: float
    spectral_flux: float = Field(ge=0.0)


class Layer2Report(BaseModel):
    cuts_per_minute: float = Field(ge=0.0)
    shot_cuts: list[ShotCut] = Field(default_factory=list)
    dead_air_spans: list[DeadAirSpan] = Field(default_factory=list)
    cut_audio_sync_score: float = Field(ge=0.0, le=100.0)
    mean_subject_motion: float = Field(ge=0.0)
    mean_camera_shake: float = Field(ge=0.0)
    timeseries_1s: list[SensoryTimeseriesPoint] = Field(default_factory=list)
    raw_10fps_psychophysics: dict[str, list[float]] = Field(default_factory=dict, exclude=True)


class RuntimeTelemetry(BaseModel):
    wall_time_sec: float = Field(ge=0.0)
    peak_rss_mb: float = Field(ge=0.0)


class Phase1Bundle(BaseModel):
    schema_version: str = "1.0.0-offline"
    input_meta: InputMeta
    layer1_hygiene: Layer1Report
    layer2_sensory: Layer2Report
    phase1_diagnostics: list[DiagnosticEvent] = Field(default_factory=list)
    runtime_telemetry: RuntimeTelemetry
