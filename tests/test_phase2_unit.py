"""Phase 2 Unit & Integration Tests (100% Offline, CapCut Edition)."""

from __future__ import annotations

import socket
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from scipy.io import wavfile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.phase2.archetype_fusion import classify_content_archetype, fuse_flight_report
from pulsescope.phase2.cognitive_load import analyze_cognitive_load
from pulsescope.phase2.narrative_heuristics import analyze_narrative_and_cohort
from pulsescope.phase2.pipeline import run_flight_analysis
from pulsescope.phase2.prosody_analyzer import analyze_prosody_and_pauses
from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase1_models import (
    AudioMetrics,
    DeadAirSpan,
    InputMeta,
    Layer1Report,
    Layer2Report,
    OCRFrameObservation,
    Phase1Bundle,
    RuntimeTelemetry,
    SafeZoneSummary,
    SensoryTimeseriesPoint,
    ShotCut,
)
from pulsescope.schemas.phase2_models import ASRReport, Layer3Report, ProsodyReport, WordToken
from scripts.generate_adversarial_mini_corpus import MINI_CORPUS_DIR, generate_adversarial_mini_corpus
from scripts.generate_phase1_fixtures import FIXTURES_DIR, generate_all_fixtures


@pytest.fixture(autouse=True)
def block_outbound_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hard guarantee: fail immediately if any Phase 2 module attempts network I/O."""

    def _blocked(*args, **kwargs):
        raise RuntimeError("OFFLINE VIOLATION: Attempted outbound network connection during Phase 2!")

    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)


def _dummy_meta(duration_sec: float = 24.0) -> InputMeta:
    return InputMeta(
        filename="unit_test.mp4",
        duration_sec=duration_sec,
        width=1080,
        height=1920,
        fps=30.0,
        is_vfr=False,
        codec="h264",
        color_primaries="bt709",
        color_transfer="bt709",
        bitrate_mbps=14.0,
        platform_preset="universal_capcut",
    )


def test_prosody_expressive_vs_monotone_and_rhetorical_pause() -> None:
    sr = 16000
    dur = 6.0
    t = np.arange(int(sr * dur), dtype=np.float32) / sr

    # 1. Expressive F0 sweeping 140 Hz <-> 260 Hz (~10.7 semitone swing) with a 0.50s pause at 2.5-3.0s
    f0_expr = 190.0 + 55.0 * np.sin(2.0 * np.pi * 0.8 * t)
    phase_expr = 2.0 * np.pi * np.cumsum(f0_expr) / sr
    sig_expr = 0.35 * np.sin(phase_expr) + 0.15 * np.sin(2.0 * phase_expr)
    sig_expr[int(2.5 * sr) : int(3.0 * sr)] = 0.0

    # 2. Flat monotone F0 locked at 150 Hz
    sig_mono = 0.35 * np.sin(2.0 * np.pi * 150.0 * t) + 0.15 * np.sin(2.0 * np.pi * 300.0 * t)

    meta = _dummy_meta(dur)
    asr = ASRReport(
        engine="unit_mock",
        is_speech_driven=True,
        word_count=8,
        speech_coverage_ratio=0.80,
        mean_wpm=160.0,
        speech_onset_sec=0.1,
        transcript_text="Why do reels fail? But here is why",
        words=[
            WordToken(word="Why", start_sec=0.1, end_sec=0.5, confidence=0.95),
            WordToken(word="do", start_sec=0.5, end_sec=0.8, confidence=0.95),
            WordToken(word="reels", start_sec=0.8, end_sec=1.3, confidence=0.95),
            WordToken(word="fail?", start_sec=1.4, end_sec=2.45, confidence=0.95),
            WordToken(word="But", start_sec=3.05, end_sec=3.4, confidence=0.95),
            WordToken(word="here", start_sec=3.5, end_sec=4.0, confidence=0.95),
            WordToken(word="is", start_sec=4.1, end_sec=4.5, confidence=0.95),
            WordToken(word="why", start_sec=4.6, end_sec=5.5, confidence=0.95),
        ],
    )
    dead_span = DeadAirSpan(
        start_sec=2.5,
        end_sec=3.0,
        duration_sec=0.5,
        capcut_tc_in="00:02:15",
        capcut_tc_out="00:03:00",
        is_intro=False,
    )

    with tempfile.TemporaryDirectory() as tmp:
        w_expr = Path(tmp) / "expr.wav"
        w_mono = Path(tmp) / "mono.wav"
        wavfile.write(str(w_expr), sr, (sig_expr * 32767).astype(np.int16))
        wavfile.write(str(w_mono), sr, (sig_mono * 32767).astype(np.int16))

        pro_expr, diags_expr, suppressed = analyze_prosody_and_pauses(w_expr, meta, asr, [dead_span], [])
        pro_mono, diags_mono, _ = analyze_prosody_and_pauses(w_mono, meta, asr, [], [])

    assert pro_expr.expressiveness_label == "EXPRESSIVE"
    assert pro_expr.pitch_std_semitones > 2.20
    assert len(pro_expr.rhetorical_pauses) == 1
    assert (2.5, 3.0) in suppressed
    assert any(d.code == "DRAMATIC_MICRO_PAUSE" for d in diags_expr)

    assert pro_mono.expressiveness_label == "MONOTONE"
    assert pro_mono.pitch_std_semitones < 1.35
    assert any(d.code == "MONOTONE_VOCAL_DELIVERY" for d in diags_mono)


def test_cognitive_load_split_attention_and_capcut_wall_of_text() -> None:
    meta = _dummy_meta(6.0)
    # Fast speech (~250 WPM = 12 words in 2.8s)
    words = [
        WordToken(word=w, start_sec=i * 0.22, end_sec=(i + 1) * 0.22, confidence=0.95)
        for i, w in enumerate(
            ["capcut", "export", "settings", "bitrate", "codec", "sharpness", "reels", "audio", "loudness", "gamma", "limit", "frame"]
        )
    ]
    asr = ASRReport(
        engine="unit_mock",
        is_speech_driven=True,
        word_count=len(words),
        speech_coverage_ratio=0.75,
        mean_wpm=245.0,
        speech_onset_sec=0.0,
        transcript_text=" ".join(w.word for w in words),
        words=words,
    )
    # Unrelated 10-word wall of text on screen + rapid cuts -> CLI > 70
    ocr = [
        OCRFrameObservation(
            time_sec=1.0,
            text="COMPLETELY UNRELATED TEN WORD PARAGRAPH ABOUT DINOSAURS FLYING OVER MOUNTAINS TODAY",
            word_count=10,
            bbox_norm=(0.1, 0.4, 0.85, 0.6),
            in_safe_zone=True,
        ),
    ]
    l2 = Layer2Report(
        cuts_per_minute=40.0,
        shot_cuts=[
            ShotCut(time_sec=0.8, capcut_tc="00:00:24", strength=0.6, audio_synced=True),
            ShotCut(time_sec=1.2, capcut_tc="00:01:06", strength=0.6, audio_synced=True),
            ShotCut(time_sec=1.6, capcut_tc="00:01:18", strength=0.6, audio_synced=True),
            ShotCut(time_sec=2.0, capcut_tc="00:02:00", strength=0.6, audio_synced=True),
        ],
        dead_air_spans=[],
        cut_audio_sync_score=100.0,
        mean_subject_motion=2.0,
        mean_camera_shake=0.0,
        timeseries_1s=[
            SensoryTimeseriesPoint(sec=s, subject_motion=1.0, camera_shake=0.0, controlled_zoom=0.0, cut_count=1, rms_dbfs=-14.0, spectral_flux=0.5)
            for s in range(6)
        ],
    )

    cli_report, diags = analyze_cognitive_load(meta, ocr, l2, asr)
    codes = {d.code for d in diags}
    assert cli_report.peak_cli > 70.0
    assert cli_report.max_words_on_screen >= 10
    assert "CAPCUT_CAPTION_WALL_OF_TEXT" in codes
    assert "COGNITIVE_OVERLOAD_SPIKE" in codes


def test_narrative_cohort_vacuum_vs_clear_hook_and_outro_bleed() -> None:
    meta = _dummy_meta(25.0)
    l1 = Layer1Report(
        status="PASS",
        score=100,
        audio_metrics=AudioMetrics(has_audio=True, integrated_lufs=-14.0, true_peak_dbtp=-1.5),
        safezone_summary=SafeZoneSummary(
            preset="universal_capcut",
            caption_collision_count=0,
            face_collision_count=0,
            capcut_end_slate_detected=False,
            watermark_detected=False,
            trailing_defect_sec=0.0,
            loop_continuity_score=80.0,
            face_presence_ratio=0.8,
            ocr_coverage_ratio=0.4,
        ),
        ocr_timeline=[],
    )
    l2 = Layer2Report(
        cuts_per_minute=0.0,
        shot_cuts=[],
        dead_air_spans=[],
        cut_audio_sync_score=100.0,
        mean_subject_motion=0.2,
        mean_camera_shake=0.0,
        timeseries_1s=[
            SensoryTimeseriesPoint(sec=s, subject_motion=0.2, camera_shake=0.0, controlled_zoom=0.0, cut_count=0, rms_dbfs=-14.0, spectral_flux=0.3)
            for s in range(25)
        ],
    )
    prosody = ProsodyReport(
        voiced_frame_ratio=0.7,
        median_f0_hz=175.0,
        pitch_std_semitones=2.8,
        prosody_score=88.0,
        expressiveness_label="EXPRESSIVE",
        rhetorical_pauses=[],
    )

    # Flop transcript: throat-clearing + 0 domain tokens in 0-5s + early CTA bleed at 16s
    flop_words = [
        WordToken(word=w, start_sec=i * 0.4, end_sec=(i + 1) * 0.4, confidence=0.9)
        for i, w in enumerate(["Hey", "guys", "welcome", "back", "wait", "till", "the", "end", "bro", "crazy", "stuff"])
    ] + [
        WordToken(word=w, start_sec=16.0 + i * 0.5, end_sec=16.4 + i * 0.5, confidence=0.9)
        for i, w in enumerate(["thanks", "for", "watching", "follow", "for", "more", "comment", "below"])
    ]
    asr_flop = ASRReport(
        engine="unit_mock",
        is_speech_driven=True,
        word_count=len(flop_words),
        speech_coverage_ratio=0.7,
        mean_wpm=150.0,
        speech_onset_sec=0.0,
        transcript_text=" ".join(w.word for w in flop_words),
        words=flop_words,
    )
    nar_flop, diags_flop = analyze_narrative_and_cohort(meta, l1, l2, asr_flop, prosody)
    flop_codes = {d.code for d in diags_flop}
    assert nar_flop.cohort_status == "FAIL"
    assert "COHORT_SEMANTIC_VACUUM" in flop_codes
    assert "WEAK_THROAT_CLEARING_HOOK" in flop_codes
    assert "PREMATURE_PAYOFF_OR_OUTRO_BLEED" in flop_codes

    # Winner transcript: crisp CapCut hook + concrete domain keywords + middle pivot
    win_tokens = [
        ("Stop", 0.0), ("using", 0.25), ("CapCut", 0.5), ("Smart", 0.8), ("HDR", 1.1),
        ("on", 1.4), ("Instagram", 1.6), ("Reels", 1.95), ("here", 2.3), ("are", 2.5),
        ("3", 2.7), ("export", 2.9), ("settings", 3.2), ("that", 3.6), ("double", 3.9),
        ("sharpness", 4.3), ("But", 9.0), ("here's", 9.4), ("the", 9.7), ("catch", 10.0),
        ("step", 15.0), ("2", 15.4), ("loudness", 15.8), ("normalization", 16.3),
    ]
    win_words = [
        WordToken(word=w, start_sec=t, end_sec=t + 0.25, confidence=0.95) for w, t in win_tokens
    ]
    asr_win = ASRReport(
        engine="unit_mock",
        is_speech_driven=True,
        word_count=len(win_words),
        speech_coverage_ratio=0.75,
        mean_wpm=165.0,
        speech_onset_sec=0.0,
        transcript_text=" ".join(w for w, _ in win_tokens),
        words=win_words,
    )
    nar_win, diags_win = analyze_narrative_and_cohort(meta, l1, l2, asr_win, prosody)
    assert nar_win.cohort_status == "PASS"
    assert nar_win.hook_score >= 70.0
    assert nar_win.premature_payoff_detected is False
    assert len(nar_win.inferred_3s_cohort_topics) >= 3


def test_end_to_end_adversarial_calm_talking_head_beats_shaky_flop_and_repeatable(tmp_path: Path) -> None:
    manifest_path = generate_adversarial_mini_corpus(MINI_CORPUS_DIR)
    winner_video = MINI_CORPUS_DIR / "winner_calm_capcut_hdr.mp4"
    flop_video = MINI_CORPUS_DIR / "flop_shaky_throat_clearing.mp4"

    rep_win_1, files_win = run_flight_analysis(winner_video, output_dir=tmp_path)
    rep_win_2, _ = run_flight_analysis(winner_video, output_dir=None)
    rep_flop, _ = run_flight_analysis(flop_video, output_dir=tmp_path)

    print(
        f"\n[ADVERSARIAL E2E] Winner({rep_win_1.content_archetype}): "
        f"Hygiene={rep_win_1.hygiene_clearance.score}, Cohort={rep_win_1.cohort_clearance.score}, "
        f"Retention={rep_win_1.retention_clearance.score} ({rep_win_1.retention_clearance.status}) | "
        f"Flop({rep_flop.content_archetype}): "
        f"Hygiene={rep_flop.hygiene_clearance.score}, Cohort={rep_flop.cohort_clearance.score}, "
        f"Retention={rep_flop.retention_clearance.score} ({rep_flop.retention_clearance.status}) | "
        f"PeakRSS={max(rep_win_1.runtime_telemetry.peak_rss_mb, rep_flop.runtime_telemetry.peak_rss_mb):.1f} MB"
    )

    # 1. Calm expressive talking-head winner beats chaotic shaky flop cleanly
    assert rep_win_1.content_archetype == "TALKING_HEAD_STORY"
    assert rep_win_1.cohort_clearance.status == "PASS"
    assert rep_win_1.retention_clearance.status == "PASS"
    assert rep_win_1.retention_clearance.score >= 70
    assert (rep_win_1.retention_clearance.score - rep_flop.retention_clearance.score) >= 20

    # 2. Exact 0.00 bit-identical repeatability across duplicate runs
    assert rep_win_1.retention_clearance.score == rep_win_2.retention_clearance.score
    assert rep_win_1.hygiene_clearance.score == rep_win_2.hygiene_clearance.score
    assert rep_win_1.cohort_clearance.score == rep_win_2.cohort_clearance.score
    assert [d.model_dump() for d in rep_win_1.diagnostics] == [
        d.model_dump() for d in rep_win_2.diagnostics
    ]

    # 3. CapCut exporter artifacts exist & contain MM:SS:FF timecodes
    assert files_win["flight_report_json"].is_file()
    assert files_win["capcut_flight_sheet_md"].is_file()
    assert files_win["capcut_timeline_markers_csv"].is_file()
    md_text = files_win["capcut_flight_sheet_md"].read_text(encoding="utf-8")
    assert "Three Orthogonal Flight Clearances" in md_text
    assert "Recommended CapCut Export Settings" in md_text

    # 4. Strict hardware RSS ceiling
    assert rep_win_1.runtime_telemetry.peak_rss_mb <= 550.0
    assert rep_flop.runtime_telemetry.peak_rss_mb <= 550.0


def test_end_to_end_non_speech_graceful_routing() -> None:
    fixtures = generate_all_fixtures(FIXTURES_DIR)
    # Phase 1 clean fixture uses pure synthetic sine tones (non-speech) -> must route gracefully
    report, _ = run_flight_analysis(fixtures["clean"], output_dir=None)
    assert report.layer3_cognitive.asr.is_speech_driven is False
    assert report.content_archetype in ("VISUAL_MONTAGE_DEMO", "CAPCUT_TEXT_SLIDESHOW")
    assert report.runtime_telemetry.peak_rss_mb <= 550.0
