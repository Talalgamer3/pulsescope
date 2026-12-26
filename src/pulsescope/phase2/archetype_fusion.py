"""Stage 3E: 4-Archetype Router, Weight-Matrix Fusion Scorer & 1s Retention Risk Curve."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from pulsescope.phase1.pipeline import _score_layer1
from pulsescope.phase1.safezone_capcut import evaluate_safezone_preset_diagnostics
from pulsescope.phase2.psychophysics import analyze_psychophysics
from pulsescope.schemas.common import ClearanceStatus, DiagnosticEvent, PlatformPreset
from pulsescope.schemas.phase1_models import Phase1Bundle
from pulsescope.schemas.phase2_models import (
    ClearanceBadge,
    ContentArchetype,
    FlightReportJSON,
    Layer3Report,
    PsychophysicsReport,
    RetentionRiskPoint,
)
from pulsescope.utils.timecode import seconds_to_capcut_tc

# Exact Archetype Retention Scoring Weight Matrix from PHASE_2_SPEC.md Section 4
ARCHETYPE_WEIGHTS: dict[ContentArchetype, dict[str, float]] = {
    "TALKING_HEAD_STORY": {
        "hook": 0.35,
        "prosody": 0.25,
        "narrative": 0.25,
        "cli_flow": 0.10,
        "visual": 0.05,
        "beat_loop": 0.00,
    },
    "FAST_EDUTAINMENT": {
        "hook": 0.30,
        "prosody": 0.15,
        "narrative": 0.20,
        "cli_flow": 0.15,
        "visual": 0.12,
        "beat_loop": 0.08,
    },
    "VISUAL_MONTAGE_DEMO": {
        "hook": 0.20,
        "prosody": 0.00,
        "narrative": 0.10,
        "cli_flow": 0.10,
        "visual": 0.35,
        "beat_loop": 0.25,
    },
    "CAPCUT_TEXT_SLIDESHOW": {
        "hook": 0.30,
        "prosody": 0.00,
        "narrative": 0.25,
        "cli_flow": 0.25,
        "visual": 0.10,
        "beat_loop": 0.10,
    },
}

_SEVERITY_RANK = {
    "CRITICAL": 0,
    "HIGH": 1,
    "WARN": 2,
    "MEDIUM": 3,
    "INFO": 4,
}


def classify_content_archetype(
    phase1: Phase1Bundle,
    layer3: Layer3Report,
) -> ContentArchetype:
    """Deterministically route video into one of 4 short-form archetypes."""
    speech_ratio = layer3.asr.speech_coverage_ratio
    face_ratio = phase1.layer1_hygiene.safezone_summary.face_presence_ratio
    ocr_ratio = phase1.layer1_hygiene.safezone_summary.ocr_coverage_ratio
    cpm = phase1.layer2_sensory.cuts_per_minute
    mean_subj = phase1.layer2_sensory.mean_subject_motion

    # 1. Calm Talking-Head or Voiceover Storyteller
    if speech_ratio >= 0.60 and cpm < 22.0 and (face_ratio >= 0.45 or ocr_ratio < 0.50):
        return "TALKING_HEAD_STORY"
    # 2. Fast-Cut Edutainment / Dynamic Captions
    if speech_ratio >= 0.55 and (cpm >= 22.0 or ocr_ratio >= 0.50):
        return "FAST_EDUTAINMENT"
    # 3. Non-Speech Visual Montage / Product Demo
    if speech_ratio < 0.35 and (cpm >= 20.0 or mean_subj >= 1.2):
        return "VISUAL_MONTAGE_DEMO"
    # 4. Non-Speech CapCut Text Slideshow
    if speech_ratio < 0.35 and ocr_ratio >= 0.45 and cpm < 20.0:
        return "CAPCUT_TEXT_SLIDESHOW"
    # 4b. General non-speech fallback (never misroute silent/music B-roll into FAST_EDUTAINMENT)
    if not layer3.asr.is_speech_driven:
        return "CAPCUT_TEXT_SLIDESHOW" if ocr_ratio >= 0.35 else "VISUAL_MONTAGE_DEMO"
    # Secondary talking-head safeguard for moderate speech coverage with slow cuts
    if layer3.asr.is_speech_driven and cpm < 18.0 and ocr_ratio < 0.45:
        return "TALKING_HEAD_STORY"
    return "FAST_EDUTAINMENT"


def _compute_visual_subscore(archetype: ContentArchetype, phase1: Phase1Bundle) -> float:
    """Compute archetype-aware visual motion & cut rhythm subscore (0..100)."""
    l2 = phase1.layer2_sensory
    shake_penalty = min(45.0, l2.mean_camera_shake * 14.0)

    if archetype == "TALKING_HEAD_STORY":
        # Deliberately NEVER penalizes low camera motion or zero cuts on talking-head storytellers
        return round(max(0.0, min(100.0, 92.0 - shake_penalty)), 1)

    if archetype == "VISUAL_MONTAGE_DEMO":
        motion_pts = min(55.0, l2.mean_subject_motion * 22.0)
        cadence_pts = 45.0 if 18.0 <= l2.cuts_per_minute <= 65.0 else (28.0 if l2.cuts_per_minute >= 10.0 else 15.0)
        return round(max(0.0, min(100.0, motion_pts + cadence_pts - shake_penalty)), 1)

    # FAST_EDUTAINMENT or CAPCUT_TEXT_SLIDESHOW
    zoom_avg = float(np.mean([p.controlled_zoom for p in l2.timeseries_1s])) if l2.timeseries_1s else 0.0
    base = 55.0 + min(25.0, l2.mean_subject_motion * 12.0 + zoom_avg * 20.0)
    if 12.0 <= l2.cuts_per_minute <= 50.0:
        base += 18.0
    elif l2.cuts_per_minute > 65.0:
        base -= 10.0
    return round(max(0.0, min(100.0, base - shake_penalty)), 1)


def fuse_flight_report(
    phase1: Phase1Bundle,
    layer3: Layer3Report,
    phase2_diagnostics: list[DiagnosticEvent],
    suppressed_dead_air_keys: set[tuple[float, float]],
    total_wall_sec: float,
    peak_rss_mb: float,
    wav_path: Path | None = None,
    video_path: Path | None = None,
) -> FlightReportJSON:
    """Fuse Layers 1, 2, 3, and 4 into 3 Orthogonal Clearances and FlightReportJSON."""
    archetype = classify_content_archetype(phase1, layer3)

    # Filter Phase 1 diagnostics:
    # 1. Suppress reclassified rhetorical micro-pauses.
    # 2. Suppress VOCAL_DROWNED_BY_BGM on non-speech / music-only videos (real-video field fix).
    # 3. Soften static visual dead-zone noise on expressive calm talking-head videos.
    is_non_speech = layer3.asr.is_non_speech
    merged_diags: list[DiagnosticEvent] = []
    for ev in phase1.phase1_diagnostics:
        key = (round(ev.start_sec, 3), round(ev.end_sec, 3))
        if ev.code == "MID_CLIP_DEAD_AIR" and key in suppressed_dead_air_keys:
            continue
        if ev.code == "VOCAL_DROWNED_BY_BGM" and is_non_speech:
            continue
        if (
            ev.code == "STATIC_VISUAL_DEAD_ZONE"
            and archetype == "TALKING_HEAD_STORY"
            and layer3.prosody.expressiveness_label == "EXPRESSIVE"
        ):
            continue
        merged_diags.append(ev)

    merged_diags.extend(phase2_diagnostics)

    # Layer 4: Psychophysics & Weibull Algorithmic Survival Engine
    psychophysics_report, psy_diags = analyze_psychophysics(
        phase1=phase1,
        layer3=layer3,
        archetype=archetype,
        existing_diagnostics=merged_diags,
        wav_path=wav_path,
        video_path=video_path,
    )
    merged_diags.extend(psy_diags)
    merged_diags.sort(key=lambda d: (_SEVERITY_RANK.get(d.severity, 9), d.start_sec, d.code))
    return _build_clearances_and_report(
        phase1=phase1,
        layer3=layer3,
        archetype=archetype,
        merged_diags=merged_diags,
        psychophysics_report=psychophysics_report,
        total_wall_sec=total_wall_sec,
        peak_rss_mb=peak_rss_mb,
    )


def _build_unified_retention_curve(
    psychophysics: PsychophysicsReport,
    diagnostics: list[DiagnosticEvent],
    fps: float,
) -> list[RetentionRiskPoint]:
    """Build unified 1s Viewer Drop-Off Risk curve directly aligned with Layer 4 hazard physics."""
    curve: list[RetentionRiskPoint] = []
    for pt in psychophysics.survival_curve_1s:
        # Map instantaneous swipe hazard [0.003..0.36] + local diagnostic pressure -> [0..100] risk
        risk = min(100.0, max(5.0, (pt.hazard_rate / 0.24) * 85.0))
        dominant = "Smooth viewer flow"
        if pt.sec == psychophysics.dropoff_cliff_sec:
            dominant = psychophysics.dropoff_cliff_reason
            risk = max(risk, 48.0)
        for ev in diagnostics:
            if ev.start_sec <= (pt.sec + 0.5) and ev.end_sec >= pt.sec and ev.severity in ("CRITICAL", "HIGH"):
                dominant = ev.title
                risk = min(100.0, max(risk, 58.0 if ev.severity == "CRITICAL" else 42.0))
                break
        curve.append(
            RetentionRiskPoint(
                sec=pt.sec,
                capcut_tc=seconds_to_capcut_tc(pt.sec, fps),
                risk_score=round(risk, 1),
                dominant_factor=dominant,
            )
        )
    return curve


def _build_clearances_and_report(
    phase1: Phase1Bundle,
    layer3: Layer3Report,
    archetype: ContentArchetype,
    merged_diags: list[DiagnosticEvent],
    psychophysics_report: PsychophysicsReport,
    total_wall_sec: float,
    peak_rss_mb: float,
) -> FlightReportJSON:
    w = ARCHETYPE_WEIGHTS[archetype]
    hook_sub = layer3.narrative.hook_score
    prosody_sub = layer3.prosody.prosody_score
    narrative_sub = layer3.narrative.escalation_score
    cli_flow_sub = max(0.0, 100.0 - layer3.cognitive_load.mean_cli)
    visual_sub = _compute_visual_subscore(archetype, phase1)
    beat_loop_sub = (
        0.5 * phase1.layer2_sensory.cut_audio_sync_score
        + 0.5 * phase1.layer1_hygiene.safezone_summary.loop_continuity_score
    )

    weighted_ret = (
        w["hook"] * hook_sub
        + w["prosody"] * prosody_sub
        + w["narrative"] * narrative_sub
        + w["cli_flow"] * cli_flow_sub
        + w["visual"] * visual_sub
        + w["beat_loop"] * beat_loop_sub
    )

    ret_penalties = {
        "INTRO_DEAD_AIR": 16.0,
        "EXCESSIVE_CAMERA_SHAKE": 18.0,
        "COHORT_SEMANTIC_VACUUM": 16.0,
        "WEAK_THROAT_CLEARING_HOOK": 12.0,
        "COGNITIVE_OVERLOAD_SPIKE": 12.0,
        "CAPCUT_END_SLATE_DETECTED": 10.0,
        "PREMATURE_PAYOFF_OR_OUTRO_BLEED": 10.0,
        "SAFEZONE_CAPTION_OCCLUSION": 8.0,
    }
    seen_pen_codes: set[str] = set()
    total_pen = 0.0
    for ev in merged_diags:
        if ev.code in ret_penalties and ev.code not in seen_pen_codes:
            total_pen += ret_penalties[ev.code]
            seen_pen_codes.add(ev.code)

    if archetype == "TALKING_HEAD_STORY" and layer3.prosody.expressiveness_label == "EXPRESSIVE":
        weighted_ret += min(12.0, (layer3.prosody.pitch_std_semitones - 2.20) * 6.0 + 4.0)

    ret_score = int(round(max(0.0, min(100.0, weighted_ret - total_pen))))
    if ret_score >= 70:
        ret_status: ClearanceStatus = "PASS"
    elif ret_score >= 50:
        ret_status = "WARN"
    else:
        ret_status = "FAIL"

    # Keep algorithmic_verdict and retention_clearance consistent (prevent contradictory PASS + STALL banners)
    if ret_status == "PASS" and psychophysics_report.algorithmic_verdict == "HIGH_200_VIEW_STALL_RISK":
        if not psychophysics_report.ghosting_risk_flags or (
            set(psychophysics_report.ghosting_risk_flags) <= {"APV_BELOW_TIER1_CURVE"}
        ):
            psychophysics_report = psychophysics_report.model_copy(
                update={
                    "algorithmic_verdict": "BORDERLINE_SEED_TEST",
                    "plain_verdict_summary": (
                        f"Good viewer flow overall — tightening {psychophysics_report.dropoff_cliff_tc} "
                        f"({psychophysics_report.dropoff_cliff_reason.lower()}) will hold even more viewers."
                    ),
                }
            )
            merged_diags = [d for d in merged_diags if d.code != "ALGORITHMIC_200_VIEW_STALL_RISK"]

    l1_status, l1_score = _score_layer1(merged_diags)
    updated_layer1 = phase1.layer1_hygiene.model_copy(update={"status": l1_status, "score": l1_score})
    l1_issue_count = sum(1 for d in merged_diags if d.layer == "layer1_hygiene" and d.severity != "INFO")
    hygiene_badge = ClearanceBadge(
        status=updated_layer1.status,
        score=updated_layer1.score,
        summary=(
            "Video shape, color, audio, and button zones look clean."
            if updated_layer1.status == "PASS"
            else f"{l1_issue_count} video, sound, or subtitle zone issue(s) to fix."
        ),
    )

    topics_str = ", ".join(layer3.narrative.inferred_3s_cohort_topics)
    cohort_badge = ClearanceBadge(
        status=layer3.narrative.cohort_status,
        score=layer3.narrative.cohort_score,
        summary=(
            f"Algorithm sees these opening topics: {topics_str}."
            if topics_str
            else "Add a short 3-word opening title so the feed knows who to show this to."
        ),
    )

    retention_badge = ClearanceBadge(
        status=ret_status,
        score=ret_score,
        summary=psychophysics_report.plain_verdict_summary or psychophysics_report.verdict_gap_summary,
    )

    risk_curve = _build_unified_retention_curve(
        psychophysics_report, merged_diags, phase1.input_meta.fps
    )

    telemetry = phase1.runtime_telemetry.model_copy(
        update={
            "wall_time_sec": round(total_wall_sec, 3),
            "peak_rss_mb": round(max(phase1.runtime_telemetry.peak_rss_mb, peak_rss_mb), 2),
        }
    )

    return FlightReportJSON(
        input_meta=phase1.input_meta,
        content_archetype=archetype,
        hygiene_clearance=hygiene_badge,
        cohort_clearance=cohort_badge,
        retention_clearance=retention_badge,
        layer1_hygiene=updated_layer1,
        layer2_sensory=phase1.layer2_sensory,
        layer3_cognitive=layer3,
        layer4_psychophysics=psychophysics_report,
        retention_risk_curve_1s=risk_curve,
        diagnostics=merged_diags,
        runtime_telemetry=telemetry,
    )


def represet_flight_report(
    report: FlightReportJSON,
    new_preset: PlatformPreset,
) -> FlightReportJSON:
    """Instant (<15ms, zero video decode) safe-zone preset re-scoring from cached OCR & face boxes."""
    updated_meta = report.input_meta.model_copy(update={"platform_preset": new_preset})
    updated_ocr, cap_cnt, face_cnt, new_sz_diags = evaluate_safezone_preset_diagnostics(
        meta=updated_meta,
        ocr_timeline=report.layer1_hygiene.ocr_timeline,
        face_timeline=report.layer1_hygiene.face_timeline,
        preset=new_preset,
    )

    preserved_diags = [
        d
        for d in report.diagnostics
        if d.code not in ("SAFEZONE_CAPTION_OCCLUSION", "FACE_SAFEZONE_CLIP", "ALGORITHMIC_200_VIEW_STALL_RISK")
    ]
    preserved_diags.extend(new_sz_diags)
    preserved_diags.sort(key=lambda d: (_SEVERITY_RANK.get(d.severity, 9), d.start_sec, d.code))

    updated_sz = report.layer1_hygiene.safezone_summary.model_copy(
        update={
            "preset": new_preset,
            "caption_collision_count": cap_cnt,
            "face_collision_count": face_cnt,
        }
    )
    updated_l1 = report.layer1_hygiene.model_copy(
        update={
            "safezone_summary": updated_sz,
            "ocr_timeline": updated_ocr,
        }
    )

    temp_p1 = Phase1Bundle(
        input_meta=updated_meta,
        layer1_hygiene=updated_l1,
        layer2_sensory=report.layer2_sensory,
        phase1_diagnostics=preserved_diags,
        runtime_telemetry=report.runtime_telemetry,
    )

    # Recompute unified Layer 4 survival with updated safe-zone occlusion spans (no FFmpeg decode)
    psy_report, psy_diags = analyze_psychophysics(
        phase1=temp_p1,
        layer3=report.layer3_cognitive,
        archetype=report.content_archetype,
        existing_diagnostics=preserved_diags,
        wav_path=None,
        video_path=None,
    )
    # Keep original signal-derived gaze/surprise/AV fields while updating survival & verdict
    psy_merged = report.layer4_psychophysics.model_copy(
        update={
            "thumbstop_3s_pct": psy_report.thumbstop_3s_pct,
            "predicted_apv_pct": psy_report.predicted_apv_pct,
            "apv_margin_pct": psy_report.apv_margin_pct,
            "dropoff_cliff_sec": psy_report.dropoff_cliff_sec,
            "dropoff_cliff_tc": psy_report.dropoff_cliff_tc,
            "dropoff_cliff_drop_pct": psy_report.dropoff_cliff_drop_pct,
            "dropoff_cliff_reason": psy_report.dropoff_cliff_reason,
            "algorithmic_verdict": psy_report.algorithmic_verdict,
            "verdict_gap_summary": psy_report.verdict_gap_summary,
            "plain_verdict_summary": psy_report.plain_verdict_summary,
            "ghosting_risk_flags": psy_report.ghosting_risk_flags,
            "survival_curve_1s": [
                orig_pt.model_copy(
                    update={
                        "survival_pct": new_pt.survival_pct,
                        "hazard_rate": new_pt.hazard_rate,
                    }
                )
                for orig_pt, new_pt in zip(
                    report.layer4_psychophysics.survival_curve_1s,
                    psy_report.survival_curve_1s,
                    strict=False,
                )
            ]
            or psy_report.survival_curve_1s,
        }
    )
    for d in psy_diags:
        if d.code == "ALGORITHMIC_200_VIEW_STALL_RISK":
            preserved_diags.append(d)
    preserved_diags.sort(key=lambda d: (_SEVERITY_RANK.get(d.severity, 9), d.start_sec, d.code))

    return _build_clearances_and_report(
        phase1=temp_p1,
        layer3=report.layer3_cognitive,
        archetype=report.content_archetype,
        merged_diags=preserved_diags,
        psychophysics_report=psy_merged,
        total_wall_sec=0.01,
        peak_rss_mb=report.runtime_telemetry.peak_rss_mb,
    )
