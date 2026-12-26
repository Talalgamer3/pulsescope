"""Phase 3 Automated Validation Suite: Non-Speech BGM Fix, FastAPI, HTTP 206, Exports & Watcher."""

from __future__ import annotations

import shutil
import socket
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.api.server import create_app
from pulsescope.phase1.pipeline import run_phase1
from pulsescope.phase2.archetype_fusion import fuse_flight_report
from pulsescope.phase2.pipeline import run_flight_analysis
from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase2_models import (
    ASRReport,
    CognitiveLoadReport,
    Layer3Report,
    NarrativeReport,
    ProsodyReport,
    WordToken,
)
from pulsescope.utils.ffmpeg_runner import get_process_rss_mb
from scripts.generate_phase1_fixtures import (
    FIXTURES_DIR,
    _draw_banner_text,
    _draw_textured_scene,
    _encode_frames_with_audio,
    generate_all_fixtures,
)


@pytest.fixture(autouse=True)
def block_non_loopback_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Block all external network sockets while allowing local loopback/ASGI test sockets."""
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex

    def _is_allowed(addr) -> bool:
        if isinstance(addr, tuple) and addr:
            host = str(addr[0])
            return host in ("127.0.0.1", "localhost", "::1")
        return False

    def _guarded_connect(self, addr):
        if not _is_allowed(addr):
            raise RuntimeError(f"OFFLINE VIOLATION: External socket connect to {addr}")
        return orig_connect(self, addr)

    def _guarded_connect_ex(self, addr):
        if not _is_allowed(addr):
            raise RuntimeError(f"OFFLINE VIOLATION: External socket connect_ex to {addr}")
        return orig_connect_ex(self, addr)

    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _guarded_connect_ex)


def _generate_music_only_bass_fixture(out_path: Path) -> Path:
    """Create a clean 1080p30 bt709 -14 LUFS music-only B-roll clip with heavy bass (SNR < 0 dB)."""
    if out_path.is_file():
        return out_path
    dur, fps, sr = 6.0, 30, 16000
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / float(sr)
    # 120 Hz bass + 5200 Hz cymbal shimmer (outside 300-3400 Hz vocal band -> negative vocal SNR!)
    # plus tiny 800 Hz pad so signal isn't zero, normalized cleanly to ~ -14 LUFS and <= -2 dBTP
    sig = (
        0.68 * np.sin(2.0 * np.pi * 120.0 * t)
        + 0.25 * np.sin(2.0 * np.pi * 5200.0 * t)
        + 0.07 * np.sin(2.0 * np.pi * 800.0 * t)
    )
    rms = float(np.sqrt(np.mean(sig * sig) + 1e-12))
    sig = sig * (0.21 / rms)
    peak = float(np.max(np.abs(sig)))
    if peak > 0.72:
        sig = sig * (0.72 / peak)
    wav = (sig * 32767.0).astype(np.int16)

    def _gen():
        for i in range(int(dur * fps)):
            frm = _draw_textured_scene(540, 960, int(i // 60), 0.5)
            _draw_banner_text(frm, "CAR INTERIOR LIGHTS", y_norm=0.52, font_scale=0.95, thickness=3)
            yield frm

    return _encode_frames_with_audio(
        out_path,
        wav,
        _gen(),
        width=540,
        height=960,
        fps=fps,
        vf="scale=1080:1920:flags=fast_bilinear",
        extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
    )


def _poll_until_done(client: TestClient, job_id: str, timeout_sec: float = 45.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        resp = client.get(f"/api/jobs/{job_id}")
        assert resp.status_code == 200
        body = resp.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.25)
    raise TimeoutError(f"Job {job_id} did not finish within {timeout_sec}s")


def test_non_speech_suppresses_vocal_drowned_and_restores_hygiene_score() -> None:
    music_clip = _generate_music_only_bass_fixture(FIXTURES_DIR / "fixture_phase3_music_broll.mp4")

    # 1. Confirm Phase 1 alone flags VOCAL_DROWNED_BY_BGM on heavy bass music (SNR < 3.5 dB)
    p1 = run_phase1(music_clip, platform_preset="universal_capcut")
    p1_codes = {d.code for d in p1.phase1_diagnostics}
    assert "VOCAL_DROWNED_BY_BGM" in p1_codes, f"Expected VOCAL_DROWNED_BY_BGM in Phase 1; metrics={p1.layer1_hygiene.audio_metrics}"

    # 2. Confirm full Phase 2 flight report suppresses VOCAL_DROWNED_BY_BGM AND restores hygiene=100 PASS
    progress_events: list[tuple[str, int, str]] = []
    report, _ = run_flight_analysis(
        music_clip,
        platform_preset="universal_capcut",
        progress_callback=lambda st, pct, msg: progress_events.append((st, pct, msg)),
    )
    final_codes = {d.code for d in report.diagnostics}
    assert report.layer3_cognitive.asr.is_non_speech is True
    assert "VOCAL_DROWNED_BY_BGM" not in final_codes
    assert report.layer1_hygiene.score == 100
    assert report.layer1_hygiene.status == "PASS"
    assert report.hygiene_clearance.score == 100
    assert report.hygiene_clearance.status == "PASS"
    assert progress_events[0][0] == "stream_hygiene"
    assert progress_events[-1][0] == "complete" and progress_events[-1][1] == 100

    # 3. Confirm VOCAL_DROWNED_BY_BGM is STILL PRESERVED when speech IS present!
    speech_layer3 = Layer3Report(
        asr=ASRReport(
            engine="unit_mock",
            is_speech_driven=True,
            word_count=15,
            speech_coverage_ratio=0.75,
            mean_wpm=160.0,
            speech_onset_sec=0.1,
            transcript_text="CapCut export settings",
            words=[WordToken(word="CapCut", start_sec=0.1, end_sec=0.5, confidence=0.95)],
        ),
        prosody=ProsodyReport(
            voiced_frame_ratio=0.7,
            median_f0_hz=180.0,
            pitch_std_semitones=2.4,
            prosody_score=84.0,
            expressiveness_label="EXPRESSIVE",
            rhetorical_pauses=[],
        ),
        cognitive_load=CognitiveLoadReport(
            mean_cli=10.0, peak_cli=15.0, overload_seconds=0, max_words_on_screen=3, mean_asr_ocr_sync=0.95, windows_1s=[]
        ),
        narrative=NarrativeReport(
            cohort_status="PASS", cohort_score=90, inferred_3s_cohort_topics=["capcut"], domain_token_count_0_5s=3,
            hook_score=80.0, escalation_score=80.0
        ),
    )
    speech_fused = fuse_flight_report(
        phase1=p1,
        layer3=speech_layer3,
        phase2_diagnostics=[],
        suppressed_dead_air_keys=set(),
        total_wall_sec=1.0,
        peak_rss_mb=120.0,
    )
    assert speech_layer3.asr.is_non_speech is False
    assert "VOCAL_DROWNED_BY_BGM" in {d.code for d in speech_fused.diagnostics}
    assert speech_fused.hygiene_clearance.score == 85
    assert speech_fused.hygiene_clearance.status == "WARN"


def test_api_health_local_analyze_media_206_exports_and_represet() -> None:
    fixtures = generate_all_fixtures(FIXTURES_DIR)
    clean_video = fixtures["clean"]

    app = create_app(watch_dir=None, default_preset="universal_capcut")
    with TestClient(app) as client:
        # 1. Health & placeholder SPA root
        h = client.get("/api/health")
        assert h.status_code == 200
        h_json = h.json()
        assert h_json["status"] == "ok"
        assert h_json["rss_mb"] <= 350.0

        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "PulseScope" in root_res.text

        # 2. Local analyze fast-path
        enq = client.post(
            "/api/analyze/local",
            json={"file_path": str(clean_video), "preset": "universal_capcut"},
        )
        assert enq.status_code == 202
        job_id = enq.json()["job_id"]

        done = _poll_until_done(client, job_id)
        assert done["status"] == "completed", f"Job failed: {done.get('error')}"
        assert done["media_url"] == f"/api/media/{job_id}"
        assert done["report"]["input_meta"]["filename"] == clean_video.name
        assert done["report"]["hygiene_clearance"]["status"] == "PASS"

        # 3. Job list contains completed job
        jobs_list = client.get("/api/jobs")
        assert jobs_list.status_code == 200
        assert any(j["job_id"] == job_id for j in jobs_list.json())

        # 4. HTTP 206 Partial Content byte-range video scrubbing
        file_size = clean_video.stat().st_size
        r206 = client.get(f"/api/media/{job_id}", headers={"Range": "bytes=0-1023"})
        assert r206.status_code == 206
        assert len(r206.content) == 1024
        assert r206.headers["accept-ranges"] == "bytes"
        assert r206.headers["content-range"] == f"bytes 0-1023/{file_size}"

        # Out-of-bounds range -> 416
        r416 = client.get(f"/api/media/{job_id}", headers={"Range": f"bytes={file_size + 50}-"})
        assert r416.status_code == 416

        # 5. CSV & Markdown CapCut exports
        csv_res = client.get(f"/api/jobs/{job_id}/export/csv")
        assert csv_res.status_code == 200
        assert "marker_index,capcut_tc_in,capcut_tc_out,severity,layer,code,short_instruction" in csv_res.text

        md_res = client.get(f"/api/jobs/{job_id}/export/md")
        assert md_res.status_code == 200
        assert "Three Orthogonal Flight Clearances" in md_res.text
        assert "Recommended CapCut Export Settings" in md_res.text

        # 6. Represet endpoint
        rep = client.post(f"/api/jobs/{job_id}/represet", json={"preset": "tiktok"})
        assert rep.status_code == 202
        rep_done = _poll_until_done(client, rep.json()["job_id"])
        assert rep_done["status"] == "completed"
        assert rep_done["report"]["input_meta"]["platform_preset"] == "tiktok"


def test_api_chunked_upload_and_validation() -> None:
    fixtures = generate_all_fixtures(FIXTURES_DIR)
    sample = fixtures["smart_hdr_vfr"]

    app = create_app()
    with TestClient(app) as client:
        # Reject unsupported extension
        bad = client.post(
            "/api/analyze/upload",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
            data={"preset": "universal_capcut"},
        )
        assert bad.status_code == 400

        # Valid streamed MP4 upload
        with sample.open("rb") as fh:
            up = client.post(
                "/api/analyze/upload",
                files={"file": (sample.name, fh, "video/mp4")},
                data={"preset": "reels"},
            )
        assert up.status_code == 202
        done = _poll_until_done(client, up.json()["job_id"])
        assert done["status"] == "completed"
        codes = {d["code"] for d in done["report"]["diagnostics"]}
        assert "CAPCUT_SMART_HDR_TRAP" in codes
        assert "VARIABLE_FRAMERATE_DRIFT" in codes


def test_folder_watcher_stability_gate_auto_ingests_capcut_export(tmp_path: Path) -> None:
    fixtures = generate_all_fixtures(FIXTURES_DIR)
    source_mp4 = fixtures["smart_hdr_vfr"]
    watch_dir = tmp_path / "CapCut_Exports"
    watch_dir.mkdir()

    # Pre-existing file before watcher starts must NOT be re-analyzed
    preexisting = watch_dir / "old_export.mp4"
    shutil.copy2(source_mp4, preexisting)

    app = create_app(watch_dir=watch_dir, default_preset="universal_capcut", poll_interval_sec=30.0)
    with TestClient(app) as client:
        watcher = app.state.watcher

        # Poll 0: pre-existing file ignored
        assert watcher.poll_once() == []

        # Simulate CapCut mid-export: partial file written (size grows across polls)
        new_export = watch_dir / "fresh_capcut_cut.mp4"
        new_export.write_bytes(b"\x00" * 512)  # <= 1024 B ignored
        assert watcher.poll_once() == []

        new_export.write_bytes(b"\x00" * 4096)  # First poll at 4096 B -> stability count=1 (not ready)
        assert watcher.poll_once() == []

        # CapCut finishes writing final valid MP4 with moov atom
        shutil.copy2(source_mp4, new_export)
        assert watcher.poll_once() == []  # 1st poll at final size -> stability count=1 (waiting)

        # 2nd consecutive poll at identical (size, mtime_ns) -> triggers auto-ingest!
        enqueued = watcher.poll_once()
        assert len(enqueued) == 1
        job = enqueued[0]
        assert job.source == "folder_watch"
        assert job.filename == "fresh_capcut_cut.mp4"

        # 3rd poll must NOT duplicate the already-processed export
        assert watcher.poll_once() == []

        done = _poll_until_done(client, job.job_id)
        assert done["status"] == "completed", f"Watched export failed: {done.get('error')}"
        assert done["source"] == "folder_watch"

    rss_mb = get_process_rss_mb()
    print(f"\n[PHASE 3 API TELEMETRY] Peak RSS after API + Watcher suite = {rss_mb:.1f} MB")
    assert rss_mb <= 350.0
