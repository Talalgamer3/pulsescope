"""Day-6 Hard Stop Gate: 30-Video Adversarial Benchmark Harness & Offline Smoke Gate."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.cli import evaluate_manifest_corpus
from scripts.generate_adversarial_mini_corpus import (
    MINI_CORPUS_DIR,
    generate_adversarial_mini_corpus,
)


@pytest.fixture(autouse=True)
def block_outbound_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _blocked(*args, **kwargs):
        raise RuntimeError("OFFLINE VIOLATION: Benchmark attempted outbound network access!")

    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked)


def test_day6_adversarial_benchmark_gate_mini_corpus() -> None:
    """Verify all 6 Day-6 Gate criteria pass 100% offline on the adversarial mini-corpus."""
    manifest_path = generate_adversarial_mini_corpus(MINI_CORPUS_DIR)
    summary = evaluate_manifest_corpus(
        manifest_path,
        preset="universal_capcut",
        check_repeatability=True,
    )

    print(
        f"\n[DAY-6 BENCHMARK GATE TELEMETRY] "
        f"videos={summary['total_videos']} | "
        f"bucket_c_recall={summary['bucket_c_recall'] * 100:.1f}% | "
        f"calm_th_pass={summary['calm_talking_head_pass_rate'] * 100:.1f}% | "
        f"mean_A={summary['mean_bucket_a_retention']:.1f} vs mean_B={summary['mean_bucket_b_retention']:.1f} "
        f"(delta={summary['separation_delta']:+.1f}) | "
        f"spearman_rho={summary['spearman_rho']:.3f} | "
        f"repeat_delta={summary['repeatability_max_delta']:.2f} | "
        f"peak_rss={summary['peak_rss_mb']:.1f} MB"
    )

    assert summary["gates"]["bucket_c_100pct_recall"], f"Bucket C recall failed: {summary}"
    assert summary["gates"]["calm_talking_head_80pct_pass"], f"Calm talking-head pass failed: {summary}"
    assert summary["gates"]["separation_delta_ge_18"], f"Separation delta < 18: {summary}"
    assert summary["gates"]["spearman_rho_ge_0_60"], f"Spearman rho < 0.60: {summary}"
    assert summary["gates"]["repeatability_zero_delta"], f"Non-zero repeatability delta: {summary}"
    assert summary["gates"]["peak_rss_le_550mb"], f"Peak RSS exceeded 550 MB: {summary}"
    assert summary["all_gates_passed"] is True
