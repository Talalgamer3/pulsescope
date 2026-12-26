"""Sequential, memory-guarded Phase 1 orchestrator (Layer 1 + Layer 2)."""

from __future__ import annotations

import gc
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from pulsescope.config import configure_low_ram_threads
from pulsescope.phase1.audio_hygiene import inspect_audio_hygiene
from pulsescope.phase1.safezone_capcut import inspect_safezone_and_capcut
from pulsescope.phase1.sensory_oscilloscope import analyze_sensory_oscilloscope
from pulsescope.phase1.stream_inspector import inspect_stream
from pulsescope.schemas.common import ClearanceStatus, DiagnosticEvent, PlatformPreset
from pulsescope.schemas.phase1_models import Layer1Report, Phase1Bundle, RuntimeTelemetry
from pulsescope.utils.ffmpeg_runner import get_process_rss_mb

_SEVERITY_PENALTY = {
    "CRITICAL": 30,
    "HIGH": 15,
    "WARN": 7,
    "MEDIUM": 4,
    "INFO": 0,
}

_SEVERITY_RANK = {
    "CRITICAL": 0,
    "HIGH": 1,
    "WARN": 2,
    "MEDIUM": 3,
    "INFO": 4,
}


def _score_layer1(diags: list[DiagnosticEvent]) -> tuple[ClearanceStatus, int]:
    """Compute deterministic Layer 1 Hygiene score (0..100) with deduplicated per-code penalties."""
    l1_diags = [d for d in diags if d.layer == "layer1_hygiene"]

    # Deduplicate repeated diagnostic codes (e.g., 3 chunks of the same bottom caption track)
    # so one fixable mistake cannot crush Hygiene to 0/100.
    max_pen_by_code: dict[str, int] = {}
    count_by_code: dict[str, int] = {}
    for d in l1_diags:
        p = _SEVERITY_PENALTY.get(d.severity, 0)
        max_pen_by_code[d.code] = max(max_pen_by_code.get(d.code, 0), p)
        count_by_code[d.code] = count_by_code.get(d.code, 0) + 1

    penalty = 0
    for code, base_p in max_pen_by_code.items():
        extra = min(6, max(0, count_by_code[code] - 1) * 3) if base_p > 0 else 0
        penalty += base_p + extra
    score = max(0, min(100, 100 - penalty))

    has_critical = any(d.severity == "CRITICAL" for d in l1_diags)
    has_high_or_warn = any(d.severity in ("HIGH", "WARN") for d in l1_diags)

    if has_critical or score < 60:
        status: ClearanceStatus = "FAIL"
    elif has_high_or_warn or score < 85:
        status = "WARN"
    else:
        status = "PASS"
    return status, score


def run_phase1(
    video_path: str | Path,
    platform_preset: PlatformPreset = "universal_capcut",
    keep_wav_path: Path | None = None,
    progress_callback: Callable[[str, int, str], None] | None = None,
    display_filename: str | None = None,
) -> Phase1Bundle:
    """Execute Phase 1 sequentially with explicit GC memory checkpoints.

    Args:
        video_path: Local path to `.mp4` or `.mov` video file.
        platform_preset: Safe-zone preset (`universal_capcut`, `tiktok`, `reels`, `shorts`).
        keep_wav_path: Optional path where the extracted 16kHz mono WAV will be saved
            for Phase 2 reuse; otherwise cleaned up automatically.
        progress_callback: Optional `(stage_key, pct, message)` listener for live SSE UI.
    """
    configure_low_ram_threads()
    src = Path(video_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Video file not found: {src}")

    def _emit(stage: str, pct: int, msg: str) -> None:
        if progress_callback is not None:
            progress_callback(stage, pct, msg)

    t0 = time.perf_counter()
    peak_rss = get_process_rss_mb()

    def _track_mem() -> None:
        nonlocal peak_rss
        peak_rss = max(peak_rss, get_process_rss_mb())

    all_diagnostics: list[DiagnosticEvent] = []

    with tempfile.TemporaryDirectory(prefix="pulsescope_") as tmp_dir:
        wav_target = keep_wav_path if keep_wav_path is not None else (Path(tmp_dir) / "audio_16k.wav")

        # Stage 1A: Stream & CapCut export traps
        _emit("stream_hygiene", 10, "Checking video shape, smoothness & color...")
        meta, stream_diags = inspect_stream(
            src,
            platform_preset=platform_preset,
            display_filename=display_filename,
        )
        all_diagnostics.extend(stream_diags)
        _track_mem()

        # Stage 1B: Audio EBU R128 loudness & 16kHz mono extraction
        _emit("audio_hygiene", 25, "Checking audio volume & vocal clarity...")
        audio_metrics, audio_diags, wav_path = inspect_audio_hygiene(src, meta, wav_target)
        all_diagnostics.extend(audio_diags)
        _track_mem()
        gc.collect()

        # Stage 1C: 2fps Safe-Zone, YuNet Face, WinRT OCR, Letterbox, CapCut End-Slate & Loop Seam
        _emit("safezone_ocr", 50, "Checking TikTok/Reels button zones & captions...")
        sz_summary, ocr_timeline, face_timeline, sz_diags = inspect_safezone_and_capcut(
            src, meta, wav_path, preset=platform_preset
        )
        all_diagnostics.extend(sz_diags)
        _track_mem()
        gc.collect()

        # Stage 2: 10fps 180x320 Sensory Oscilloscope (Shake vs Motion, Cuts, Dead-Air)
        _emit("sensory_oscilloscope", 72, "Scanning cuts, camera shake & silent pauses...")
        layer2_report, l2_diags = analyze_sensory_oscilloscope(
            src, meta, wav_path, ocr_timeline=ocr_timeline
        )
        all_diagnostics.extend(l2_diags)
        _track_mem()
        gc.collect()

    l1_status, l1_score = _score_layer1(all_diagnostics)
    all_diagnostics.sort(key=lambda d: (_SEVERITY_RANK.get(d.severity, 9), d.start_sec, d.code))

    layer1_report = Layer1Report(
        status=l1_status,
        score=l1_score,
        audio_metrics=audio_metrics,
        safezone_summary=sz_summary,
        ocr_timeline=ocr_timeline,
        face_timeline=face_timeline,
    )

    wall_sec = round(time.perf_counter() - t0, 3)
    telemetry = RuntimeTelemetry(
        wall_time_sec=wall_sec,
        peak_rss_mb=round(peak_rss, 2),
    )

    return Phase1Bundle(
        input_meta=meta,
        layer1_hygiene=layer1_report,
        layer2_sensory=layer2_report,
        phase1_diagnostics=all_diagnostics,
        runtime_telemetry=telemetry,
    )
