"""Stage 3F: CapCut-first report exporter (flight_report.json, Flight Sheet MD, Markers CSV)."""

from __future__ import annotations

import csv
from pathlib import Path

from pulsescope.schemas.phase2_models import FlightReportJSON


def _badge_icon(status: str) -> str:
    return {"PASS": "[PASS]", "WARN": "[WARN]", "FAIL": "[FAIL]"}.get(status, f"[{status}]")


def render_capcut_flight_sheet_md(report: FlightReportJSON) -> str:
    """Render human-scannable CapCut_Flight_Sheet.md matching PHASE_2_SPEC Section 5."""
    meta = report.input_meta
    l1_aud = report.layer1_hygiene.audio_metrics
    l3_nar = report.layer3_cognitive.narrative
    l3_pro = report.layer3_cognitive.prosody
    l3_cli = report.layer3_cognitive.cognitive_load
    l4_psy = report.layer4_psychophysics

    topics = ", ".join(f"`{t}`" for t in l3_nar.inferred_3s_cohort_topics) or "_None detected yet_"
    diag_codes = {d.code for d in report.diagnostics}
    verdict_label = {
        "CLEARED_FOR_EXPANSION": "Strong Retention Flow",
        "BORDERLINE_SEED_TEST": "Needs Hook & Pacing Polish",
        "HIGH_200_VIEW_STALL_RISK": "High Swipe-Away Risk",
    }.get(l4_psy.algorithmic_verdict, l4_psy.algorithmic_verdict)

    lines: list[str] = [
        f"# PulseScope CapCut Pre-Flight Checklist — `{meta.filename}`",
        "",
        "## 0. Viewer Retention Summary",
        "",
        f"- **Overall Flow:** **{verdict_label}**",
        f"- **Key Takeaway:** {l4_psy.plain_verdict_summary or l4_psy.verdict_gap_summary}",
        f"- **Biggest Drop-Off Risk Point:** `{l4_psy.dropoff_cliff_tc}` ({l4_psy.dropoff_cliff_reason})",
        "",
        "## 1. Three Orthogonal Flight Clearances",
        "",
        "| Check | Status | Score | Summary |",
        "| :--- | :---: | :---: | :--- |",
        f"| **Video & Sound Quality** | **{_badge_icon(report.hygiene_clearance.status)}** | `{report.hygiene_clearance.score}/100` | {report.hygiene_clearance.summary} |",
        f"| **First 3s Hook & Topic** | **{_badge_icon(report.cohort_clearance.status)}** | `{report.cohort_clearance.score}/100` | {report.cohort_clearance.summary} |",
        f"| **Viewer Retention Flow** | **{_badge_icon(report.retention_clearance.status)}** | `{report.retention_clearance.score}/100` | {report.retention_clearance.summary} |",
        "",
        "## 2. Export & Speech Overview",
        "",
        f"- **Opening Topics Seen by Feed:** {topics}",
        f"- **Video File:** `{meta.width}x{meta.height}` · `{meta.fps} fps` ({'Variable' if meta.is_vfr else 'Constant'}) · `{meta.codec}`",
        f"- **Transcript Heard:** {report.layer3_cognitive.asr.transcript_text[:240] or '_No spoken dialogue detected_'}",
        f"- **Offline Scan Time:** `{report.runtime_telemetry.wall_time_sec:.2f}s` · `Peak RAM {report.runtime_telemetry.peak_rss_mb:.1f} MB`",
        "",
        "## 3. Ordered CapCut Timeline Fixes (`MM:SS:FF` Playhead)",
        "",
    ]

    actionable = [d for d in report.diagnostics if d.severity != "INFO"]
    if not actionable:
        lines.append("All technical, safe-zone, pacing, and narrative checks passed. Ready to export and upload.")
    else:
        lines.extend(
            [
                "| Priority | Playhead (`MM:SS:FF`) | Code & Issue | Exact CapCut Fix Recipe |",
                "| :---: | :---: | :--- | :--- |",
            ]
        )
        for ev in actionable:
            tc_span = f"`{ev.capcut_tc_in}` -> `{ev.capcut_tc_out}`"
            issue = f"**{ev.code}**: {ev.title}"
            recipe = ev.capcut_action_recipe.replace("|", "/")
            lines.append(f"| **{ev.severity}** | {tc_span} | {issue} | {recipe} |")

    # Tailored CapCut Export Dialog Preset Box
    target_fps = "30fps" if ("FAKE_60FPS_INTERPOLATION" in diag_codes or meta.fps < 50) else "60fps"
    hdr_note = "OFF (MANDATORY — switch Modify -> Color Space to SDR Rec.709!)" if "CAPCUT_SMART_HDR_TRAP" in diag_codes else "OFF (SDR Rec.709)"
    audio_note = "Enable 'Loudness normalization' (~-14 LUFS)" if (
        "AUDIO_TOO_QUIET" in diag_codes or "TRUE_PEAK_CLIPPING" in diag_codes or "AUDIO_OVER_COMPRESSED" in diag_codes
    ) else "Keep current level (~-14 LUFS, <= -1.0 dBTP)"

    lines.extend(
        [
            "",
            "## 4. Recommended CapCut Export Settings",
            "",
            "```text",
            "Resolution:            1080p (1080 x 1920, 9:16)",
            "Bitrate:               Recommended (or Custom 15,000 kbps CBR/VBR)",
            "Codec:                 H.264",
            "Format:                MP4",
            f"Frame rate:            {target_fps} (Constant)",
            f"Smart HDR / Color:     {hdr_note}",
            f"Audio Normalization:   {audio_note}",
            "Default Ending Clip:   DELETE before export",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def export_capcut_bundle(report: FlightReportJSON, output_dir: Path) -> dict[str, Path]:
    """Write flight_report.json, CapCut_Flight_Sheet.md, and CapCut_Timeline_Markers.csv."""
    output_dir.mkdir(parents=True, exist_ok=True)

    json_path = output_dir / "flight_report.json"
    md_path = output_dir / "CapCut_Flight_Sheet.md"
    csv_path = output_dir / "CapCut_Timeline_Markers.csv"

    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(render_capcut_flight_sheet_md(report), encoding="utf-8")

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "marker_index",
                "capcut_tc_in",
                "capcut_tc_out",
                "severity",
                "layer",
                "code",
                "short_instruction",
            ]
        )
        for idx, ev in enumerate(report.diagnostics, start=1):
            writer.writerow(
                [
                    idx,
                    ev.capcut_tc_in,
                    ev.capcut_tc_out,
                    ev.severity,
                    ev.layer,
                    ev.code,
                    f"{ev.title} — {ev.capcut_action_recipe}",
                ]
            )

    return {
        "flight_report_json": json_path,
        "capcut_flight_sheet_md": md_path,
        "capcut_timeline_markers_csv": csv_path,
    }
