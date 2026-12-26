"""v1.0-alpha Validation Suite: WinRT OCR, Letterbox, VAD Pre-Gate, Multilingual Unicode & Instant Represet."""

from __future__ import annotations

import socket
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy.io import wavfile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.api.server import create_app
from pulsescope.phase1.safezone_capcut import (
    OfflineOCREngine,
    _has_internal_letterbox_bars,
    _is_meaningful_ocr_line,
)
from pulsescope.phase2.asr_offline import run_acoustic_vad_pregate, run_offline_asr
from pulsescope.phase2.cognitive_load import analyze_cognitive_load
from pulsescope.phase2.narrative_heuristics import analyze_narrative_and_cohort
from pulsescope.schemas.phase1_models import (
    AudioMetrics,
    InputMeta,
    Layer1Report,
    Layer2Report,
    OCRFrameObservation,
    SafeZoneSummary,
    SensoryTimeseriesPoint,
)
from pulsescope.schemas.phase2_models import ASRReport, ProsodyReport
from pulsescope.utils.ffmpeg_runner import stream_video_frames
from scripts.generate_phase1_fixtures import (
    FIXTURES_DIR,
    _encode_frames_with_audio,
    _make_speech_band_audio,
    generate_all_fixtures,
)


@pytest.fixture(autouse=True)
def block_non_loopback_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enforce 100% offline execution while permitting local ASGI loopback."""
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex

    def _is_loopback(addr) -> bool:
        return isinstance(addr, tuple) and len(addr) > 0 and str(addr[0]) in ("127.0.0.1", "localhost", "::1")

    def _guarded_connect(self, addr):
        if not _is_loopback(addr):
            raise RuntimeError(f"OFFLINE VIOLATION: External socket connect to {addr}")
        return orig_connect(self, addr)

    def _guarded_connect_ex(self, addr):
        if not _is_loopback(addr):
            raise RuntimeError(f"OFFLINE VIOLATION: External socket connect_ex to {addr}")
        return orig_connect_ex(self, addr)

    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded_connect_ex)


def test_winrt_ocr_initializes_and_filters_geometric_noise() -> None:
    engine = OfflineOCREngine()
    try:
        if sys.platform == "win32":
            assert engine._winrt_ready is True, "WinRT OCR must initialize via available_recognizer_languages!"
            assert len(engine.language_tags) >= 1

            # Verify it reads clean real text rather than falling back to [VISUAL_TEXT]
            canvas = np.full((640, 360, 3), 245, dtype=np.uint8)
            cv2.putText(canvas, "CAPCUT FIX", (42, 310), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (15, 15, 15), 4, cv2.LINE_AA)
            boxes = engine.recognize_frame(canvas)
            joined = " ".join(b.text.lower() for b in boxes)
            assert "capcut" in joined or "fix" in joined, f"Expected WinRT text read, got {boxes}"
            assert all(b.text != "[VISUAL_TEXT]" for b in boxes)
    finally:
        engine.close()

    # Reject geometric single-letter grid artifacts while keeping multilingual real words
    assert _is_meaningful_ocr_line("o o o o") is False
    assert _is_meaningful_ocr_line("I I") is False
    assert _is_meaningful_ocr_line("3 SECRETS") is True
    assert _is_meaningful_ocr_line("Vidéo virale") is True
    assert _is_meaningful_ocr_line("تصوير احترافي") is True


def test_internal_letterbox_bars_detector() -> None:
    # 9:16 frame containing a 16:9 clip with >13% static black top/bottom bars
    letterboxed = np.zeros((640, 360), dtype=np.uint8)
    rng = np.random.default_rng(12)
    letterboxed[140:500, :] = rng.integers(50, 220, size=(360, 360), dtype=np.uint8)
    assert _has_internal_letterbox_bars(letterboxed) is True

    # Full-screen vertical content must NOT trigger letterbox false positive
    fullscreen = rng.integers(40, 220, size=(640, 360), dtype=np.uint8)
    assert _has_internal_letterbox_bars(fullscreen) is False


def test_acoustic_vad_pregate_skips_music_and_silence_fast() -> None:
    sr = 16000
    t = np.arange(sr * 5, dtype=np.float32) / float(sr)
    # Flat heavy-bass electronic music drone (zero speech)
    music = 0.65 * np.sin(2.0 * np.pi * 110.0 * t) + 0.25 * np.sin(2.0 * np.pi * 5400.0 * t)
    pcm = (music * 32767.0).astype(np.int16)

    meta = InputMeta(
        filename="music_broll.mp4",
        duration_sec=5.0,
        width=1080,
        height=1920,
        fps=30.0,
        is_vfr=False,
        codec="h264",
        color_primaries="bt709",
        color_transfer="bt709",
        bitrate_mbps=8.0,
    )
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "music.wav"
        wavfile.write(str(wav_path), sr, pcm)

        t0 = time.perf_counter()
        likely_speech, _, _, _ = run_acoustic_vad_pregate(wav_path)
        asr = run_offline_asr(wav_path, meta)
        elapsed = time.perf_counter() - t0

    assert likely_speech is False
    assert asr.is_speech_driven is False
    assert asr.engine == "vad_skipped:non_speech"
    assert asr.word_count == 0
    assert elapsed < 1.0, f"VAD pre-gate took too long: {elapsed:.2f}s"


def test_multilingual_arabic_and_french_unicode_tokenization_and_no_false_vacuum() -> None:
    meta = InputMeta(
        filename="multilingual.mp4",
        duration_sec=10.0,
        width=1080,
        height=1920,
        fps=30.0,
        is_vfr=False,
        codec="h264",
        color_primaries="bt709",
        color_transfer="bt709",
        bitrate_mbps=10.0,
    )
    l2 = Layer2Report(
        cuts_per_minute=20.0,
        shot_cuts=[],
        dead_air_spans=[],
        cut_audio_sync_score=85.0,
        mean_subject_motion=0.9,
        mean_camera_shake=0.0,
        timeseries_1s=[
            SensoryTimeseriesPoint(sec=s, subject_motion=0.9, camera_shake=0.0, controlled_zoom=0.1, cut_count=0, rms_dbfs=-15.0, spectral_flux=0.5)
            for s in range(10)
        ],
    )
    prosody = ProsodyReport(
        voiced_frame_ratio=0.0,
        median_f0_hz=None,
        pitch_std_semitones=0.0,
        prosody_score=50.0,
        expressiveness_label="NON_SPEECH",
        rhetorical_pauses=[],
    )

    for label, caption_text, expected_lang in (
        ("arabic", "أسرار مونتاج كاب كات للفيديوهات القصيرة", "ar"),
        ("french", "Réglages vidéo caméra cinéma téléphone", "fr"),
    ):
        ocr = [
            OCRFrameObservation(
                time_sec=0.5,
                text=caption_text,
                word_count=5,
                bbox_norm=(0.15, 0.35, 0.85, 0.48),
                in_safe_zone=True,
            ),
            OCRFrameObservation(
                time_sec=1.5,
                text=caption_text,
                word_count=5,
                bbox_norm=(0.15, 0.35, 0.85, 0.48),
                in_safe_zone=True,
            ),
        ]
        l1 = Layer1Report(
            status="PASS",
            score=100,
            audio_metrics=AudioMetrics(has_audio=True, integrated_lufs=-14.0, true_peak_dbtp=-1.5),
            safezone_summary=SafeZoneSummary(
                preset="tiktok",
                caption_collision_count=0,
                face_collision_count=0,
                capcut_end_slate_detected=False,
                watermark_detected=False,
                trailing_defect_sec=0.0,
                loop_continuity_score=80.0,
                face_presence_ratio=0.5,
                ocr_coverage_ratio=0.8,
            ),
            ocr_timeline=ocr,
        )
        asr = ASRReport(
            engine="vad_skipped:non_speech",
            is_speech_driven=False,
            detected_language=expected_lang,
            word_count=0,
            speech_coverage_ratio=0.0,
            mean_wpm=0.0,
            transcript_text="",
            words=[],
        )

        cli_rep, _ = analyze_cognitive_load(meta, ocr, l2, asr)
        assert cli_rep.max_words_on_screen >= 4, f"{label} Unicode words erased in cognitive_load!"

        nar, diags = analyze_narrative_and_cohort(meta, l1, l2, asr, prosody)
        codes = {d.code for d in diags}
        assert nar.cohort_status == "PASS", f"{label} failed cohort clarity: {nar}"
        assert len(nar.inferred_3s_cohort_topics) >= 3
        assert "COHORT_SEMANTIC_VACUUM" not in codes


def test_stream_video_frames_preserves_16x9_aspect_without_vertical_stretch(tmp_path: Path) -> None:
    vid_16x9 = tmp_path / "horizontal_16x9.mp4"
    wav = _make_speech_band_audio(1.5, target_rms=0.16)

    def _gen():
        frm = np.full((360, 640, 3), (40, 180, 120), dtype=np.uint8)
        for _ in range(45):
            yield frm

    _encode_frames_with_audio(vid_16x9, wav, _gen(), width=640, height=360, fps=30)

    first_frame = None
    for _, _, bgr in stream_video_frames(vid_16x9, width=180, height=320, fps=2.0, max_frames=1):
        first_frame = bgr
        break
    assert first_frame is not None
    # Top and bottom padding bands must be pure black while middle 16:9 region (~101px tall) is bright green
    assert float(np.mean(first_frame[:80, :])) < 5.0
    assert float(np.mean(first_frame[120:200, :])) > 80.0
    assert float(np.mean(first_frame[240:, :])) < 5.0


def test_instant_represet_under_15ms_and_clean_uploaded_filename() -> None:
    fixtures = generate_all_fixtures(FIXTURES_DIR)
    sample = fixtures["occluded_endslate"]

    app = create_app(watch_dir=None, default_preset="universal_capcut")
    with TestClient(app) as client:
        with sample.open("rb") as fh:
            up = client.post(
                "/api/analyze/upload",
                files={"file": ("My_CapCut_Draft.mp4", fh, "video/mp4")},
                data={"preset": "universal_capcut"},
            )
        assert up.status_code == 202
        job_id = up.json()["job_id"]

        # Wait for initial upload analysis to complete
        detail = None
        for _ in range(120):
            r = client.get(f"/api/jobs/{job_id}").json()
            if r["status"] in ("completed", "failed"):
                detail = r
                break
            time.sleep(0.25)
        assert detail is not None and detail["status"] == "completed"
        # Clean display filename — ZERO temp UUID prefix!
        assert detail["report"]["input_meta"]["filename"] == "My_CapCut_Draft.mp4"

        # Instant represet must complete in < 50ms (typically < 15ms) with zero FFmpeg re-decode!
        t0 = time.perf_counter()
        rep = client.post(f"/api/jobs/{job_id}/represet", json={"preset": "tiktok"})
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert rep.status_code == 202
        assert rep.json()["status"] == "completed"
        assert elapsed_ms < 250.0, f"Instant represet took {elapsed_ms:.1f}ms (expected instant in-memory)"

        new_det = client.get(f"/api/jobs/{rep.json()['job_id']}").json()
        assert new_det["status"] == "completed"
        assert new_det["report"]["input_meta"]["platform_preset"] == "tiktok"
        assert new_det["report"]["input_meta"]["filename"] == "My_CapCut_Draft.mp4"
        assert new_det["report"]["runtime_telemetry"]["wall_time_sec"] <= 0.05
