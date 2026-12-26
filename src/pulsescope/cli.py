"""Unified Typer CLI for PulseScope (`pulsescope analyze` & `pulsescope benchmark`)."""

from __future__ import annotations

import json
import threading
import webbrowser
from pathlib import Path
from typing import Optional

import numpy as np
import typer
from rich.console import Console
from rich.table import Table
from scipy.stats import spearmanr

from pulsescope.phase2.pipeline import run_flight_analysis
from pulsescope.schemas.common import PlatformPreset

app = typer.Typer(
    name="pulsescope",
    help="PulseScope — 100% Offline, CapCut-First Pre-Publish Flight Simulator.",
    add_completion=False,
)
console = Console()


def _status_style(status: str) -> str:
    return {"PASS": "bold green", "WARN": "bold yellow", "FAIL": "bold red"}.get(status, "white")


@app.command()
def analyze(
    video: Path = typer.Argument(..., exists=True, readable=True, help="Path to local .mp4/.mov video."),
    preset: PlatformPreset = typer.Option(
        "universal_capcut",
        "--preset",
        "-p",
        help="Safe-zone preset: universal_capcut, tiktok, reels, shorts.",
    ),
    out: Path = typer.Option(
        Path("reports"),
        "--out",
        "-o",
        help="Output directory for flight_report.json, CapCut_Flight_Sheet.md, and Markers CSV.",
    ),
) -> None:
    """Run 3-Layer 100% offline flight simulation and export CapCut fix sheets."""
    report, paths = run_flight_analysis(video, platform_preset=preset, output_dir=out)

    tbl = Table(title=f"PulseScope Flight Clearances — {report.input_meta.filename}")
    tbl.add_column("Flight Gate", style="bold")
    tbl.add_column("Status", justify="center")
    tbl.add_column("Score", justify="right")
    tbl.add_column("Summary")

    for label, badge in (
        ("Ingest & CapCut Hygiene", report.hygiene_clearance),
        ("3s Seed Cohort Clarity", report.cohort_clearance),
        ("Retention Architecture", report.retention_clearance),
    ):
        tbl.add_row(
            label,
            f"[{_status_style(badge.status)}]{badge.status}[/]",
            f"{badge.score}/100",
            badge.summary,
        )
    console.print(tbl)
    console.print(
        f"Archetype: [bold cyan]{report.content_archetype}[/] | "
        f"ASR: {report.layer3_cognitive.asr.engine} ({report.layer3_cognitive.asr.word_count} words) | "
        f"Wall: {report.runtime_telemetry.wall_time_sec:.2f}s | "
        f"Peak RSS: {report.runtime_telemetry.peak_rss_mb:.1f} MB"
    )
    if paths:
        console.print(f"CapCut Flight Sheet -> {paths['capcut_flight_sheet_md']}")
        console.print(f"CapCut Markers CSV  -> {paths['capcut_timeline_markers_csv']}")


def evaluate_manifest_corpus(
    manifest_path: Path,
    preset: PlatformPreset = "universal_capcut",
    check_repeatability: bool = True,
) -> dict:
    """Run headless Day-6 Adversarial Benchmark Gate over a manifest.json corpus."""
    base_dir = manifest_path.resolve().parent
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("manifest.json must be a non-empty JSON array of video entries.")

    results = []
    bucket_a_scores: list[float] = []
    bucket_b_scores: list[float] = []
    calm_th_total = 0
    calm_th_pass = 0
    bucket_c_total_defects = 0
    bucket_c_detected_defects = 0
    rank_pred: list[float] = []
    rank_truth: list[float] = []
    peak_rss_all = 0.0
    repeatability_max_delta = 0.0

    for idx, entry in enumerate(entries):
        vpath = Path(entry["file"])
        if not vpath.is_absolute():
            vpath = (base_dir / vpath).resolve()
        bucket = str(entry["bucket"])
        is_calm_th = bool(entry.get("is_calm_talking_head", False))
        actual_apv = entry.get("actual_apv_pct")
        injected = list(entry.get("injected_defects") or [])

        report, _ = run_flight_analysis(vpath, platform_preset=preset, output_dir=None)
        peak_rss_all = max(peak_rss_all, report.runtime_telemetry.peak_rss_mb)

        # Verify bit-identical repeatability on the first clip
        if check_repeatability and idx == 0:
            report_repeat, _ = run_flight_analysis(vpath, platform_preset=preset, output_dir=None)
            delta_ret = abs(report.retention_clearance.score - report_repeat.retention_clearance.score)
            delta_hyg = abs(report.hygiene_clearance.score - report_repeat.hygiene_clearance.score)
            delta_coh = abs(report.cohort_clearance.score - report_repeat.cohort_clearance.score)
            same_diags = [d.model_dump() for d in report.diagnostics] == [
                d.model_dump() for d in report_repeat.diagnostics
            ]
            repeatability_max_delta = float(max(delta_ret, delta_hyg, delta_coh)) + (0.0 if same_diags else 1.0)

        codes = {d.code for d in report.diagnostics}
        ret_score = float(report.retention_clearance.score)

        if bucket == "A_WINNER":
            bucket_a_scores.append(ret_score)
            if is_calm_th:
                calm_th_total += 1
                if report.retention_clearance.status != "FAIL" and ret_score >= 70.0:
                    calm_th_pass += 1
            rank_pred.append(ret_score)
            rank_truth.append(float(actual_apv) if actual_apv is not None else 85.0)
        elif bucket == "B_FLOP":
            bucket_b_scores.append(ret_score)
            rank_pred.append(ret_score)
            rank_truth.append(float(actual_apv) if actual_apv is not None else 25.0)
        elif bucket == "C_SABOTAGED":
            for defect_code in injected:
                bucket_c_total_defects += 1
                if defect_code in codes:
                    bucket_c_detected_defects += 1

        results.append(
            {
                "file": vpath.name,
                "bucket": bucket,
                "archetype": report.content_archetype,
                "hygiene": report.hygiene_clearance.score,
                "cohort": report.cohort_clearance.score,
                "retention": report.retention_clearance.score,
                "retention_status": report.retention_clearance.status,
                "codes": sorted(codes),
                "wall_sec": report.runtime_telemetry.wall_time_sec,
                "peak_rss_mb": report.runtime_telemetry.peak_rss_mb,
            }
        )

    bucket_c_recall = (
        round(bucket_c_detected_defects / float(bucket_c_total_defects), 4)
        if bucket_c_total_defects > 0
        else 1.0
    )
    calm_th_pass_rate = (
        round(calm_th_pass / float(calm_th_total), 4) if calm_th_total > 0 else 1.0
    )
    mean_a = round(float(np.mean(bucket_a_scores)), 2) if bucket_a_scores else 0.0
    mean_b = round(float(np.mean(bucket_b_scores)), 2) if bucket_b_scores else 0.0
    separation_delta = round(mean_a - mean_b, 2)

    if len(rank_pred) >= 2 and len(set(rank_truth)) > 1 and len(set(rank_pred)) > 1:
        rho_val = float(spearmanr(rank_pred, rank_truth).statistic)
    else:
        rho_val = 0.0

    gates = {
        "bucket_c_100pct_recall": bucket_c_recall >= 1.0,
        "calm_talking_head_80pct_pass": calm_th_pass_rate >= 0.80,
        "separation_delta_ge_18": separation_delta >= 18.0,
        "spearman_rho_ge_0_60": rho_val >= 0.60,
        "repeatability_zero_delta": repeatability_max_delta == 0.0,
        "peak_rss_le_550mb": peak_rss_all <= 550.0,
    }

    return {
        "total_videos": len(results),
        "bucket_c_recall": bucket_c_recall,
        "calm_talking_head_pass_rate": calm_th_pass_rate,
        "mean_bucket_a_retention": mean_a,
        "mean_bucket_b_retention": mean_b,
        "separation_delta": separation_delta,
        "spearman_rho": round(rho_val, 4),
        "repeatability_max_delta": repeatability_max_delta,
        "peak_rss_mb": round(peak_rss_all, 2),
        "gates": gates,
        "all_gates_passed": all(gates.values()),
        "per_video": results,
    }


@app.command()
def benchmark(
    manifest: Path = typer.Option(..., "--manifest", "-m", exists=True, help="Path to corpus manifest.json."),
    preset: PlatformPreset = typer.Option("universal_capcut", "--preset", "-p"),
    report_out: Optional[Path] = typer.Option(None, "--out", "-o", help="Optional JSON output file."),
) -> None:
    """Execute the Day-6 Adversarial Benchmark Gate across a labeled corpus manifest."""
    summary = evaluate_manifest_corpus(manifest, preset=preset)

    tbl = Table(title="PulseScope Day-6 Adversarial Benchmark Gate")
    tbl.add_column("Gate Criterion")
    tbl.add_column("Observed", justify="right")
    tbl.add_column("Requirement", justify="right")
    tbl.add_column("Pass?", justify="center")

    rows = [
        ("Bucket C Defect Recall", f"{summary['bucket_c_recall'] * 100:.1f}%", "100.0%", summary["gates"]["bucket_c_100pct_recall"]),
        ("Calm Talking-Head Pass Rate", f"{summary['calm_talking_head_pass_rate'] * 100:.1f}%", ">= 80.0%", summary["gates"]["calm_talking_head_80pct_pass"]),
        ("Bucket A - B Separation Delta", f"{summary['separation_delta']:+.1f} pts", ">= +18.0 pts", summary["gates"]["separation_delta_ge_18"]),
        ("Spearman Rank Correlation", f"{summary['spearman_rho']:.3f}", ">= 0.600", summary["gates"]["spearman_rho_ge_0_60"]),
        ("2-Run Repeatability Variance", f"{summary['repeatability_max_delta']:.2f}", "0.00", summary["gates"]["repeatability_zero_delta"]),
        ("Peak Process RSS", f"{summary['peak_rss_mb']:.1f} MB", "<= 550.0 MB", summary["gates"]["peak_rss_le_550mb"]),
    ]
    for name, obs, req, ok in rows:
        tbl.add_row(name, obs, req, "[bold green]PASS[/]" if ok else "[bold red]FAIL[/]")
    console.print(tbl)

    if report_out is not None:
        report_out.parent.mkdir(parents=True, exist_ok=True)
        report_out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        console.print(f"Benchmark JSON saved -> {report_out}")

    if not summary["all_gates_passed"]:
        raise typer.Exit(code=1)


@app.command()
def ui(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (127.0.0.1 recommended for offline security)."),
    port: int = typer.Option(8420, "--port", "-P", help="Local port for the single-process Studio server."),
    watch: Optional[Path] = typer.Option(
        None,
        "--watch",
        "-w",
        exists=True,
        file_okay=False,
        dir_okay=True,
        help="Optional CapCut Exports folder to watch and auto-analyze new .mp4/.mov files.",
    ),
    preset: PlatformPreset = typer.Option(
        "universal_capcut",
        "--preset",
        "-p",
        help="Default safe-zone preset for UI uploads & watched exports.",
    ),
    no_browser: bool = typer.Option(
        False,
        "--no-browser",
        help="Start server without auto-opening the default browser.",
    ),
) -> None:
    """Launch the single-process 100% offline PulseScope Studio server."""
    import uvicorn

    from pulsescope.api.server import create_app

    fastapi_app = create_app(watch_dir=watch, default_preset=preset)
    url = f"http://{host}:{port}"
    console.print(f"[bold]PulseScope Offline Studio[/] listening on [cyan]{url}[/]")
    if watch is not None:
        console.print(f"Watching CapCut export folder: [green]{watch.resolve()}[/]")

    if not no_browser:
        threading.Timer(0.9, lambda: webbrowser.open(url)).start()

    uvicorn.run(fastapi_app, host=host, port=port, workers=1, log_level="info")


if __name__ == "__main__":
    app()
