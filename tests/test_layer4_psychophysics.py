"""Layer 4 Automated Validation Suite: Spectral Saliency, KL Surprise, A/V Coherence, Weibull S(t) & 200-View Gate."""

from __future__ import annotations

import math
import socket
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.phase2.pipeline import run_flight_analysis
from pulsescope.phase2.psychophysics import (
    PsychophysicsStreamAccumulator,
    analyze_psychophysics,
    compute_lagged_av_coherence,
    compute_spectral_residual_saliency,
    required_apv_for_duration,
)
from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase1_models import (
    AudioMetrics,
    InputMeta,
    Layer1Report,
    Layer2Report,
    Phase1Bundle,
    RuntimeTelemetry,
    SafeZoneSummary,
    SensoryTimeseriesPoint,
)
from pulsescope.schemas.phase2_models import (
    ASRReport,
    CognitiveLoadReport,
    CognitiveWindow,
    Layer3Report,
    NarrativeReport,
    ProsodyReport,
)
from pulsescope.utils.ffmpeg_runner import get_process_rss_mb
from scripts.generate_phase1_fixtures import FIXTURES_DIR, generate_all_fixtures


@pytest.fixture(autouse=True)
def block_all_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enforce 100% offline execution across all Layer 4 psychophysics tests."""

    def _deny(*args, **kwargs):
        raise RuntimeError(f"OFFLINE VIOLATION: socket call attempted with {args}")

    monkeypatch.setattr(socket.socket, "connect", _deny)
    monkeypatch.setattr(socket.socket, "connect_ex", _deny)


def _build_mock_bundle_with_trace(
    duration_sec: float,
    trace: dict[str, list[float]],
    *,
    watermark: bool = False,
    end_slate: bool = False,
    cohort_pass: bool = True,
    hook_score: float = 84.0,
    throat_clearing: bool = False,
    expressive: bool = True,
    cli_val: float = 18.0,
    shake_val: float = 0.2,
) -> tuple[Phase1Bundle, Layer3Report, list[DiagnosticEvent]]:
    n_secs = int(math.ceil(duration_sec))
    meta = InputMeta(
        filename="synthetic_test.mp4",
        duration_sec=duration_sec,
        width=1080,
        height=1920,
        fps=30.0,
        is_vfr=False,
        codec="h264",
        color_primaries="bt709",
        color_transfer="bt709",
        bitrate_mbps=12.0,
        platform_preset="universal_capcut",
    )
    l1 = Layer1Report(
        status="PASS",
        score=100,
        audio_metrics=AudioMetrics(
            has_audio=True,
            integrated_lufs=-14.0,
            true_peak_dbtp=-1.5,
            lra_lu=6.0,
            speech_to_bgm_snr_db=12.0,
        ),
        safezone_summary=SafeZoneSummary(
            preset="universal_capcut",
            caption_collision_count=0,
            face_collision_count=0,
            capcut_end_slate_detected=end_slate,
            watermark_detected=watermark,
            trailing_defect_sec=0.0,
            loop_continuity_score=86.0,
            face_presence_ratio=0.7,
            ocr_coverage_ratio=0.6,
        ),
        ocr_timeline=[],
    )
    l2 = Layer2Report(
        cuts_per_minute=24.0,
        shot_cuts=[],
        dead_air_spans=[],
        cut_audio_sync_score=82.0,
        mean_subject_motion=1.4,
        mean_camera_shake=shake_val,
        timeseries_1s=[
            SensoryTimeseriesPoint(
                sec=s,
                subject_motion=1.4,
                camera_shake=shake_val,
                controlled_zoom=0.2,
                cut_count=0,
                rms_dbfs=-16.0,
                spectral_flux=1.2,
            )
            for s in range(n_secs)
        ],
        raw_10fps_psychophysics=trace,
    )
    p1 = Phase1Bundle(
        input_meta=meta,
        layer1_hygiene=l1,
        layer2_sensory=l2,
        phase1_diagnostics=[],
        runtime_telemetry=RuntimeTelemetry(wall_time_sec=0.5, peak_rss_mb=110.0),
    )
    l3 = Layer3Report(
        asr=ASRReport(
            engine="mock",
            is_speech_driven=True,
            word_count=28,
            speech_coverage_ratio=0.82,
            mean_wpm=165.0,
            speech_onset_sec=0.1,
            transcript_text="CapCut export retention hook secret",
            words=[],
        ),
        prosody=ProsodyReport(
            voiced_frame_ratio=0.75,
            median_f0_hz=175.0,
            pitch_std_semitones=2.6 if expressive else 0.7,
            prosody_score=88.0 if expressive else 38.0,
            expressiveness_label="EXPRESSIVE" if expressive else "MONOTONE",
            rhetorical_pauses=[],
        ),
        cognitive_load=CognitiveLoadReport(
            mean_cli=cli_val,
            peak_cli=cli_val,
            overload_seconds=n_secs if cli_val > 70 else 0,
            max_words_on_screen=4,
            mean_asr_ocr_sync=0.92,
            windows_1s=[
                CognitiveWindow(
                    sec=s,
                    wpm=165.0,
                    words_on_screen=4,
                    new_ocr_wps=2.5,
                    asr_ocr_sync=0.92,
                    cli_score=cli_val,
                    load_band="OVERLOAD" if cli_val > 70 else ("ELEVATED" if cli_val > 45 else "OPTIMAL"),
                )
                for s in range(n_secs)
            ],
        ),
        narrative=NarrativeReport(
            cohort_status="PASS" if cohort_pass else "FAIL",
            cohort_score=90 if cohort_pass else 20,
            inferred_3s_cohort_topics=["video_editing"] if cohort_pass else [],
            domain_token_count_0_5s=3 if cohort_pass else 0,
            hook_score=hook_score,
            throat_clearing_detected=throat_clearing,
            escalation_score=82.0,
        ),
    )
    return p1, l3, []


def test_spectral_residual_saliency_entropy_and_centroid_tracking() -> None:
    # 1. Focused single bright anchor in upper-third vs dense full-frame noise clutter
    focused = np.full((320, 180), 18, dtype=np.uint8)
    cv2.circle(focused, (90, 72), 20, 245, -1)  # normalized target ~ (0.50, 0.225)
    h_foc, cx_foc, cy_foc = compute_spectral_residual_saliency(focused)

    rng = np.random.default_rng(42)
    cluttered = rng.integers(0, 255, size=(320, 180), dtype=np.uint8)
    h_clut, _, _ = compute_spectral_residual_saliency(cluttered)

    assert h_foc < h_clut - 0.15, f"Expected focused entropy ({h_foc}) << cluttered ({h_clut})"
    assert abs(cx_foc - 0.50) < 0.10
    assert abs(cy_foc - 0.225) < 0.10


def test_saccadic_cut_jump_and_bayesian_habituation_detection() -> None:
    acc = PsychophysicsStreamAccumulator(sample_fps=10.0)

    # First 1.0s (10 frames): bright focal subject near top (y ~ 0.16)
    top_bgr = np.full((320, 180, 3), (22, 20, 20), dtype=np.uint8)
    cv2.circle(top_bgr, (90, 52), 22, (40, 190, 250), -1)

    # Next 6.0s (60 frames): cut at t=1.0s where subject teleports to bottom (y ~ 0.84) and freezes!
    bot_bgr = np.full((320, 180, 3), (22, 20, 20), dtype=np.uint8)
    cv2.circle(bot_bgr, (90, 268), 22, (240, 80, 40), -1)

    for k in range(70):
        ts = round(k * 0.1, 2)
        bgr = top_bgr if k < 10 else bot_bgr
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        acc.update(ts, hsv, gray, is_cut=(k == 10), subject_motion=0.2)

    trace = acc.to_dict()
    p1, l3, diags = _build_mock_bundle_with_trace(
        7.0,
        trace,
        expressive=False,  # monotone / non-compensated static freeze
    )
    psy, psy_diags = analyze_psychophysics(p1, l3, "FAST_EDUTAINMENT", diags)
    codes = {d.code for d in psy_diags}

    assert len(psy.saccadic_jumps) == 1
    assert psy.saccadic_jumps[0].jump_height_pct > 35.0
    assert "SACCADIC_GAZE_JUMP" in codes
    assert psy.habituation_decay_seconds >= 1
    assert "NEURAL_HABITUATION_DECAY" in codes


def test_lagged_av_coherence_detects_100ms_coupled_pulses_vs_wallpaper() -> None:
    n = 80
    vis = np.zeros(n, dtype=np.float32)
    aud_coupled = np.zeros(n, dtype=np.float32)
    for idx in (8, 20, 34, 48, 62, 72):
        vis[idx : idx + 2] = 5.0
        aud_coupled[idx + 1 : idx + 3] = 5.0  # +100ms audio lag (within +-150ms binding window)

    rho_sync, lag_ms, score_sync = compute_lagged_av_coherence(vis, aud_coupled)
    assert rho_sync > 0.70
    assert abs(lag_ms) == 100
    assert score_sync >= 95.0

    # Orthogonal decoupled 'wallpaper' audio
    rng = np.random.default_rng(7)
    aud_rand = rng.uniform(0.0, 1.0, size=n).astype(np.float32)
    rho_wall, _, score_wall = compute_lagged_av_coherence(vis, aud_rand)
    assert rho_wall < 0.30
    assert score_wall < score_sync - 30.0


def test_weibull_survival_curve_and_200_view_graduation_gate_verdicts() -> None:
    # Verify exact duration-adjusted Tier-1 APV curve formula
    expected_12s = round(52.0 + 48.0 * math.exp(-12.0 / 22.0), 1)
    assert required_apv_for_duration(12.0) == expected_12s
    assert required_apv_for_duration(8.0) > required_apv_for_duration(35.0)

    dur = 10.0
    n_f = 100
    good_trace = {
        "ts": [round(k * 0.1, 2) for k in range(n_f)],
        "h_gaze": [0.60] * n_f,
        "cx": [0.50] * n_f,
        "cy": [0.42] * n_f,
        "d_kl": [0.09] * n_f,
        "is_cut": [1.0 if k in (25, 50, 75) else 0.0 for k in range(n_f)],
        "subj": [1.6] * n_f,
        "micro_diff": [float((k % 7) + 1) * 2.5 for k in range(n_f)],
    }

    # 1. Strong hook, cohort clarity, focused gaze, clean pace -> CLEARED_FOR_EXPANSION
    p1_win, l3_win, d_win = _build_mock_bundle_with_trace(
        dur, good_trace, cohort_pass=True, hook_score=88.0, expressive=True, cli_val=16.0
    )
    psy_win, _ = analyze_psychophysics(p1_win, l3_win, "FAST_EDUTAINMENT", d_win)
    assert psy_win.algorithmic_verdict == "CLEARED_FOR_EXPANSION"
    assert psy_win.predicted_apv_pct >= psy_win.required_apv_pct
    assert psy_win.thumbstop_3s_pct >= 68.0
    # Monotonic non-increasing Weibull survival curve S(t)
    surv_vals = [pt.survival_pct for pt in psy_win.survival_curve_1s]
    assert all(surv_vals[i] >= surv_vals[i + 1] for i in range(len(surv_vals) - 1))

    # 2. Throat-clearing semantic vacuum + watermark + overload -> HIGH_200_VIEW_STALL_RISK
    bad_trace = {**good_trace, "h_gaze": [0.93] * n_f, "d_kl": [0.005] * n_f}
    p1_flop, l3_flop, d_flop = _build_mock_bundle_with_trace(
        dur,
        bad_trace,
        watermark=True,
        cohort_pass=False,
        hook_score=22.0,
        throat_clearing=True,
        expressive=False,
        cli_val=86.0,
        shake_val=2.4,
    )
    psy_flop, flop_diags = analyze_psychophysics(p1_flop, l3_flop, "FAST_EDUTAINMENT", d_flop)
    assert psy_flop.algorithmic_verdict == "HIGH_200_VIEW_STALL_RISK"
    assert "THIRD_PARTY_WATERMARK_SUPPRESSION" in psy_flop.ghosting_risk_flags
    assert "COHORT_SEMANTIC_VACUUM" in psy_flop.ghosting_risk_flags
    assert any(d.code == "ALGORITHMIC_200_VIEW_STALL_RISK" for d in flop_diags)


def test_e2e_flight_analysis_populates_layer4_within_incremental_ram_budget() -> None:
    fixtures = generate_all_fixtures(FIXTURES_DIR)
    rss_before = get_process_rss_mb()
    report, _ = run_flight_analysis(fixtures["clean"], platform_preset="universal_capcut")
    rss_after = get_process_rss_mb()

    psy = report.layer4_psychophysics
    assert len(psy.survival_curve_1s) >= 5
    assert 0.0 <= psy.gaze_lock_score <= 100.0
    assert -1.0 <= psy.av_mutual_corr_rho <= 1.0
    assert psy.algorithmic_verdict in (
        "CLEARED_FOR_EXPANSION",
        "BORDERLINE_SEED_TEST",
        "HIGH_200_VIEW_STALL_RISK",
    )
    assert report.runtime_telemetry.peak_rss_mb <= 550.0
    assert (rss_after - rss_before) <= 25.0 or rss_after <= 240.0
