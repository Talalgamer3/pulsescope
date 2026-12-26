"""Day-3 Pass/Fail Validation Suite for PulseScope Phase 1 (100% Offline, CapCut Edition)."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.phase1.pipeline import run_phase1
from pulsescope.utils.timecode import capcut_tc_to_seconds, seconds_to_capcut_tc
from scripts.generate_phase1_fixtures import FIXTURES_DIR, generate_all_fixtures


@pytest.fixture(scope="session")
def phase1_fixtures() -> dict[str, Path]:
    return generate_all_fixtures(FIXTURES_DIR)


@pytest.fixture(autouse=True)
def block_outbound_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enforce 100% offline runtime: fail immediately if any code opens a socket."""

    def _blocked_connect(*args, **kwargs):
        raise RuntimeError("OFFLINE VIOLATION: Attempted outbound network connection during analysis!")

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked_connect)


def test_capcut_timecode_conversion() -> None:
    assert seconds_to_capcut_tc(0.0, 30.0) == "00:00:00"
    assert seconds_to_capcut_tc(0.45, 30.0) == "00:00:13"
    assert seconds_to_capcut_tc(0.55, 30.0) == "00:00:16"
    assert seconds_to_capcut_tc(1.80, 30.0) == "00:01:24"
    assert seconds_to_capcut_tc(65.5, 30.0) == "01:05:15"
    assert abs(capcut_tc_to_seconds("00:01:24", 30.0) - 1.8) < 1e-6


def test_fixture1_clean_capcut_passes_with_zero_false_positives(phase1_fixtures: dict[str, Path]) -> None:
    bundle = run_phase1(phase1_fixtures["clean"], platform_preset="universal_capcut")

    assert bundle.input_meta.width == 1080
    assert bundle.input_meta.height == 1920
    assert bundle.input_meta.is_vfr is False
    assert bundle.layer1_hygiene.status == "PASS", (
        f"Expected PASS on clean fixture, got {bundle.layer1_hygiene.status} "
        f"with diags={[ (d.code, d.severity, d.detail) for d in bundle.phase1_diagnostics ]}"
    )

    severe = [d for d in bundle.phase1_diagnostics if d.severity in ("CRITICAL", "HIGH")]
    assert not severe, f"Unexpected CRITICAL/HIGH false positives on clean fixture: {severe}"
    assert bundle.layer1_hygiene.safezone_summary.caption_collision_count == 0
    assert bundle.layer1_hygiene.safezone_summary.capcut_end_slate_detected is False
    assert bundle.runtime_telemetry.peak_rss_mb <= 400.0


def test_fixture2_smart_hdr_and_vfr_detected(phase1_fixtures: dict[str, Path]) -> None:
    bundle = run_phase1(phase1_fixtures["smart_hdr_vfr"], platform_preset="universal_capcut")
    codes = {d.code: d.severity for d in bundle.phase1_diagnostics}

    assert bundle.input_meta.is_vfr is True
    assert codes.get("CAPCUT_SMART_HDR_TRAP") == "CRITICAL"
    assert codes.get("VARIABLE_FRAMERATE_DRIFT") == "CRITICAL"
    assert bundle.layer1_hygiene.status == "FAIL"


def test_fixture3_quiet_and_true_peak_clipping_detected(phase1_fixtures: dict[str, Path]) -> None:
    bundle = run_phase1(phase1_fixtures["quiet_clipped"], platform_preset="universal_capcut")
    codes = {d.code: d for d in bundle.phase1_diagnostics}

    assert "AUDIO_TOO_QUIET" in codes, f"Expected AUDIO_TOO_QUIET; metrics={bundle.layer1_hygiene.audio_metrics}"
    assert "TRUE_PEAK_CLIPPING" in codes, f"Expected TRUE_PEAK_CLIPPING; metrics={bundle.layer1_hygiene.audio_metrics}"
    assert codes["AUDIO_TOO_QUIET"].severity == "HIGH"
    assert codes["TRUE_PEAK_CLIPPING"].severity == "HIGH"


def test_fixture4_occluded_caption_and_capcut_endslate_detected(phase1_fixtures: dict[str, Path]) -> None:
    bundle = run_phase1(phase1_fixtures["occluded_endslate"], platform_preset="universal_capcut")
    codes = {d.code: d for d in bundle.phase1_diagnostics}

    assert "SAFEZONE_CAPTION_OCCLUSION" in codes, (
        f"Missing SAFEZONE_CAPTION_OCCLUSION; ocr={bundle.layer1_hygiene.ocr_timeline[:5]}"
    )
    assert "CAPCUT_END_SLATE_DETECTED" in codes
    assert codes["CAPCUT_END_SLATE_DETECTED"].severity == "CRITICAL"
    assert bundle.layer1_hygiene.safezone_summary.caption_collision_count >= 1
    assert bundle.layer1_hygiene.safezone_summary.capcut_end_slate_detected is True


def test_fixture5_intro_dead_air_and_shake_vs_subject_motion(phase1_fixtures: dict[str, Path]) -> None:
    bundle = run_phase1(phase1_fixtures["dead_air_shake"], platform_preset="universal_capcut")
    codes = {d.code: d for d in bundle.phase1_diagnostics}

    assert "INTRO_DEAD_AIR" in codes, f"Missing INTRO_DEAD_AIR; spans={bundle.layer2_sensory.dead_air_spans}"
    intro_ev = codes["INTRO_DEAD_AIR"]
    assert intro_ev.severity == "CRITICAL"
    assert intro_ev.capcut_tc_in == "00:00:00"
    # 0.55s at 30fps -> frame 15..18 depending on 25ms audio bin quantization
    assert 0.45 <= intro_ev.end_sec <= 0.65

    assert "EXCESSIVE_CAMERA_SHAKE" in codes, (
        f"Missing EXCESSIVE_CAMERA_SHAKE; mean_shake={bundle.layer2_sensory.mean_camera_shake}, "
        f"mean_subj={bundle.layer2_sensory.mean_subject_motion}"
    )
    # Strict separation: camera shake must NOT inflate productive foreground subject motion
    assert bundle.layer2_sensory.mean_camera_shake > bundle.layer2_sensory.mean_subject_motion * 2.0
    assert bundle.layer2_sensory.mean_subject_motion < 1.0


def test_fixture6_hardware_budget_gate_30s_1080p(phase1_fixtures: dict[str, Path]) -> None:
    bundle = run_phase1(phase1_fixtures["bench_30s"], platform_preset="universal_capcut")
    print(
        f"\n[HARDWARE BUDGET TELEMETRY] 30s 1080p30 -> "
        f"wall_time={bundle.runtime_telemetry.wall_time_sec:.2f}s | "
        f"peak_rss={bundle.runtime_telemetry.peak_rss_mb:.1f} MB | "
        f"cuts={len(bundle.layer2_sensory.shot_cuts)} | "
        f"ocr_obs={len(bundle.layer1_hygiene.ocr_timeline)}"
    )
    assert bundle.runtime_telemetry.peak_rss_mb <= 400.0
    assert bundle.runtime_telemetry.wall_time_sec <= 12.0
