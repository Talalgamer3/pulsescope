"""Unit & API tests for the server-orchestrated 3-Seat Pre-Publish Review Council."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.api.ai_council import (
    CouncilAuditResult,
    build_telemetry_dossier,
    load_hidden_council_skills,
)
from pulsescope.api.server import create_app
from pulsescope.phase2.pipeline import run_flight_analysis
from scripts.generate_phase1_fixtures import FIXTURES_DIR, generate_all_fixtures


def _sample_council_json() -> str:
    payload = CouncilAuditResult(
        clearance_status="CAUTION",
        clearance_headline="Tighten the 0:00.0–0:01.5 opening and normalize audio before posting.",
        overall_publish_score=74,
        algorithm_seat={
            "distribution_gate": "NICHE_PUSH",
            "platform_target": "tiktok",
            "summary": "Clear topic framing after 1.5s, but initial dead air costs early thumbstop.",
            "levers": [
                {"name": "thumbstop_3s", "score_0_100": 64, "verdict": "Opening motion starts late."},
                {"name": "completion_and_loop", "score_0_100": 78, "verdict": "Steady mid-clip cadence."},
                {"name": "share_save_trigger", "score_0_100": 72, "verdict": "Useful visual proof."},
                {"name": "comment_friction", "score_0_100": 68, "verdict": "Moderate debate potential."},
            ],
            "suppression_risks": ["Quiet integrated loudness below -16 LUFS."],
        },
        engineer_seat={
            "audio_mix_forensics": [
                {
                    "metric_cited": "integrated_lufs=-14.7 LUFS",
                    "status": "PASS",
                    "finding": "Loudness sits within target mobile feed range.",
                    "capcut_param_fix": "Keep Audio -> Loudness Normalization at 0 dB.",
                }
            ],
            "pacing_and_rhythm_audit": [
                {
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                    "metric_cited": "thumbstop_3s=82.1%",
                    "finding": "Opening 2s lacks a spoken or visual title anchor.",
                    "capcut_param_fix": "Insert 3-word text hook at 0:00.0.",
                }
            ],
            "visual_safezone_compliance": [
                {
                    "start_sec": 0.0,
                    "end_sec": 15.0,
                    "metric_cited": "caption_collision_count=0",
                    "finding": "No caption overlaps detected inside TikTok UI chrome.",
                    "capcut_param_fix": "No safe-zone Y-axis shift needed.",
                }
            ],
        },
        viewer_seat={
            "doomscroller_monologue": [
                {
                    "timestamp_sec": 0.5,
                    "thought": "What am I looking at? Give me the payoff in 1 second or I swipe.",
                    "swipe_risk": "CRITICAL",
                },
                {
                    "timestamp_sec": 3.0,
                    "thought": "Okay, the cut woke me up—let's see where this goes.",
                    "swipe_risk": "LOW",
                },
            ],
            "rewritten_hooks": [
                {
                    "angle": "Contrarian",
                    "spoken_line": "Stop exporting CapCut videos with default settings.",
                    "on_screen_text": "FIX YOUR CAPCUT EXPORT",
                    "visual_direction": "Punch-in 115% on the export toggle at 0:00.0.",
                },
                {
                    "angle": "Curiosity Gap",
                    "spoken_line": "One hidden toggle decides if your reel dies at 200 views.",
                    "on_screen_text": "THE 200-VIEW EXPORT TRAP",
                    "visual_direction": "Flash red warning box over the HDR switch.",
                },
                {
                    "angle": "High-Stakes Result",
                    "spoken_line": "Here is how to double clarity in 10 seconds.",
                    "on_screen_text": "INSTANT 1080P CLARITY FIX",
                    "visual_direction": "Side-by-side split before/after at 0:00.2.",
                },
            ],
        },
        cut_orders=[
            {
                "id": "co-1",
                "priority": "P0_BLOCKER",
                "command": "PUNCH_IN",
                "target_layer": "hook",
                "start_sec": 0.0,
                "end_sec": 2.0,
                "title": "Anchor 0:00.0–0:02.0 with a 3-word title hook",
                "why_it_hurts": "Viewers scroll past unexplained openings before context lands.",
                "exact_capcut_action": "Add Text -> 4-word hook headline centered in upper safe zone at 0:00.0.",
            }
        ],
    )
    return payload.model_dump_json()


def test_hidden_skills_loader_and_telemetry_dossier() -> None:
    merged = load_hidden_council_skills()
    assert "SEAT 1 — PLATFORM RANKING" in merged
    assert "SEAT 2 — SENIOR BROADCAST" in merged
    assert "SEAT 3 — 11 PM DOOMSCROLLER" in merged

    fixtures = generate_all_fixtures(FIXTURES_DIR)
    report, _ = run_flight_analysis(fixtures["clean"], output_dir=None)
    dossier = build_telemetry_dossier(report, platform="tiktok")

    assert dossier["target_platform"] == "tiktok"
    assert "audio_metrics" in dossier["layer1_hygiene"]
    assert "top_hazard_windows" in dossier["layer4_psychophysics"]
    assert len(dossier["layer4_psychophysics"]["top_hazard_windows"]) >= 1


def test_ai_council_endpoint_proxy_cleanup_and_sdk_guardrails() -> None:
    fixtures = generate_all_fixtures(FIXTURES_DIR)
    sample_video = fixtures["clean"]

    captured: dict[str, object] = {
        "proxy_paths": [],
        "deleted_files": [],
        "configs": [],
        "contents": [],
    }

    class _FakeFiles:
        def upload(self, *, file: str):
            p = Path(file)
            captured["proxy_paths"].append(p)
            assert p.is_file() and p.stat().st_size > 0
            return SimpleNamespace(
                name="files/mock-proxy-123",
                uri="https://generativelanguage.googleapis.com/v1beta/files/mock-proxy-123",
                state=SimpleNamespace(name="PROCESSING"),
            )

        def get(self, *, name: str):
            return SimpleNamespace(
                name=name,
                uri="https://generativelanguage.googleapis.com/v1beta/files/mock-proxy-123",
                state=SimpleNamespace(name="ACTIVE"),
            )

        def delete(self, *, name: str):
            captured["deleted_files"].append(name)

    class _FakeModels:
        def generate_content(self, *, model: str, contents, config):
            captured["model"] = model
            captured["contents"] = contents
            captured["configs"].append(config)
            return SimpleNamespace(text=_sample_council_json())

    class _FakeClient:
        def __init__(self, *, api_key: str) -> None:
            captured["api_key"] = api_key
            self.files = _FakeFiles()
            self.models = _FakeModels()

    app = create_app()
    with TestClient(app) as client:
        # Enqueue & wait for sample job via local analyze endpoint
        res = client.post(
            "/api/analyze/local",
            json={"file_path": str(sample_video), "preset": "tiktok"},
        )
        assert res.status_code == 202
        job_id = res.json()["job_id"]

        # Poll until completed
        for _ in range(80):
            det = client.get(f"/api/jobs/{job_id}").json()
            if det["status"] == "completed":
                break
            import time
            time.sleep(0.25)
        assert det["status"] == "completed"

        # 1. Missing X-Gemini-Api-Key -> 400
        missing_key = client.post(
            f"/api/jobs/{job_id}/ai-council",
            json={"model": "gemini-4-hydrogen", "platform": "tiktok", "thinking_level": "HIGH"},
        )
        assert missing_key.status_code == 400

        # 2. Valid call with mocked genai.Client
        with patch("pulsescope.api.ai_council.genai.Client", _FakeClient):
            ok = client.post(
                f"/api/jobs/{job_id}/ai-council",
                headers={"X-Gemini-Api-Key": "AIzaMockSecretKey"},
                json={"model": "gemini-4-hydrogen", "platform": "tiktok", "thinking_level": "HIGH"},
            )
        assert ok.status_code == 200, ok.text
        data = ok.json()
        assert data["clearance_status"] == "CAUTION"
        assert data["overall_publish_score"] == 74
        assert len(data["cut_orders"]) == 1
        assert len(data["viewer_seat"]["rewritten_hooks"]) == 3

        # Verify persisted on job detail
        refetched = client.get(f"/api/jobs/{job_id}").json()
        assert refetched["ai_council"] is not None
        assert refetched["ai_council"]["clearance_status"] == "CAUTION"

    # Verify proxy deleted, remote file deleted, fps=2.0, and banned params unset
    assert len(captured["proxy_paths"]) == 1
    assert not captured["proxy_paths"][0].exists()
    assert captured["deleted_files"] == ["files/mock-proxy-123"]
    assert captured["model"] == "gemini-4-hydrogen"

    video_part = captured["contents"][0]
    assert video_part.video_metadata.fps == 2.0

    cfg = captured["configs"][0]
    assert cfg.temperature is None
    assert cfg.top_p is None
    assert cfg.top_k is None
    assert cfg.max_output_tokens is None
    assert cfg.thinking_config.thinking_budget is None
    assert str(cfg.thinking_config.thinking_level).endswith("HIGH")
