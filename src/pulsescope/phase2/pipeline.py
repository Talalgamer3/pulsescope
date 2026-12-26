"""Unified sequential Phase 1 + Phase 2 offline flight simulation pipeline."""

from __future__ import annotations

import gc
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from pulsescope.config import configure_low_ram_threads
from pulsescope.phase1.pipeline import run_phase1
from pulsescope.phase2.archetype_fusion import fuse_flight_report
from pulsescope.phase2.asr_offline import DEFAULT_WHISPER_MODEL, run_offline_asr
from pulsescope.phase2.capcut_exporter import export_capcut_bundle
from pulsescope.phase2.cognitive_load import analyze_cognitive_load
from pulsescope.phase2.narrative_heuristics import analyze_narrative_and_cohort
from pulsescope.phase2.prosody_analyzer import analyze_prosody_and_pauses
from pulsescope.schemas.common import PlatformPreset
from pulsescope.schemas.phase2_models import FlightReportJSON, Layer3Report
from pulsescope.utils.ffmpeg_runner import get_process_rss_mb


def run_flight_analysis(
    video_path: str | Path,
    platform_preset: PlatformPreset = "universal_capcut",
    output_dir: Path | None = None,
    whisper_model_path: Path = DEFAULT_WHISPER_MODEL,
    progress_callback: Callable[[str, int, str], None] | None = None,
    display_filename: str | None = None,
) -> tuple[FlightReportJSON, dict[str, Path]]:
    """Run full 100% offline 4-Layer Flight Simulation sequentially (`Peak RSS <= 550 MB`)."""
    configure_low_ram_threads()
    src = Path(video_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Video file not found: {src}")

    def _emit(stage: str, pct: int, msg: str) -> None:
        if progress_callback is not None:
            progress_callback(stage, pct, msg)

    t0 = time.perf_counter()
    peak_rss = get_process_rss_mb()

    def _track() -> None:
        nonlocal peak_rss
        peak_rss = max(peak_rss, get_process_rss_mb())

    with tempfile.TemporaryDirectory(prefix="ps_flight_") as tmp_dir:
        shared_wav = Path(tmp_dir) / "audio_16k.wav"

        # Layers 1 & 2 (retaining 16kHz mono WAV for Layer 3 reuse — zero duplicate decode)
        phase1 = run_phase1(
            src,
            platform_preset=platform_preset,
            keep_wav_path=shared_wav,
            progress_callback=progress_callback,
            display_filename=display_filename,
        )
        _track()
        gc.collect()

        wav_arg = shared_wav if shared_wav.is_file() else None
        ocr_hint = " ".join(
            obs.text for obs in phase1.layer1_hygiene.ocr_timeline if obs.text != "[VISUAL_TEXT]"
        )[:600]

        # Stage 3A: VAD-gated isolated subprocess offline ASR
        _emit("offline_asr", 86, "Listening for speech and hook timing...")
        asr = run_offline_asr(
            wav_arg,
            phase1.input_meta,
            model_path=whisper_model_path,
            ocr_hint_text=ocr_hint,
        )
        _track()
        gc.collect()

        # Stage 3B: Acoustic F0 prosody & rhetorical micro-pause reclassification
        _emit("cognitive_fusion", 94, "Checking voice energy, captions & story flow...")
        prosody, prosody_diags, suppressed_keys = analyze_prosody_and_pauses(
            wav_arg,
            phase1.input_meta,
            asr,
            phase1.layer2_sensory.dead_air_spans,
            phase1.phase1_diagnostics,
        )
        _track()

        # Stage 3C: Per-second Cognitive Load Index (CLI_t) & CapCut caption audit
        cognitive_load, cli_diags = analyze_cognitive_load(
            phase1.input_meta,
            phase1.layer1_hygiene.ocr_timeline,
            phase1.layer2_sensory,
            asr,
        )
        _track()

        # Stage 3D: 0-5s Seed Cohort Clarity, 0-3.5s Hook FSM, Escalation & Payoff Timing
        narrative, narrative_diags = analyze_narrative_and_cohort(
            phase1.input_meta,
            phase1.layer1_hygiene,
            phase1.layer2_sensory,
            asr,
            prosody,
        )
        _track()

        layer3 = Layer3Report(
            asr=asr,
            prosody=prosody,
            cognitive_load=cognitive_load,
            narrative=narrative,
        )

        # Stage 4: Psychophysics & Weibull Algorithmic Survival (inside tmp_dir while shared_wav exists)
        _emit("psychophysics_survival", 97, "Simulating Weibull survival curve & 200-view gate...")
        total_wall = time.perf_counter() - t0
        report = fuse_flight_report(
            phase1=phase1,
            layer3=layer3,
            phase2_diagnostics=[*prosody_diags, *cli_diags, *narrative_diags],
            suppressed_dead_air_keys=suppressed_keys,
            total_wall_sec=total_wall,
            peak_rss_mb=peak_rss,
            wav_path=wav_arg,
            video_path=src,
        )
        _track()
        report.runtime_telemetry.wall_time_sec = round(time.perf_counter() - t0, 3)
        report.runtime_telemetry.peak_rss_mb = round(
            max(report.runtime_telemetry.peak_rss_mb, peak_rss), 2
        )
        gc.collect()

    exported: dict[str, Path] = {}
    if output_dir is not None:
        target = output_dir / src.stem
        exported = export_capcut_bundle(report, target)

    _emit("complete", 100, "Flight report ready.")
    return report, exported
