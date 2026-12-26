"""Server-orchestrated 3-Seat Pre-Publish Review Council (Gemini + Layer 1-4 Telemetry Fusion)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from pulsescope.config import DEFAULT_THREADS
from pulsescope.schemas.phase2_models import FlightReportJSON
from pulsescope.utils.ffmpeg_runner import resolve_binary

SKILLS_DIR = Path(__file__).resolve().parent / "skills"
SKILL_FILENAMES = (
    "skill_platform_algorithm.md",
    "skill_video_engineer.md",
    "skill_brutal_viewer.md",
)

CouncilModel = Literal[
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
]
CouncilPlatform = Literal["tiktok", "reels", "shorts", "capcut"]
CouncilThinkingLevel = Literal["HIGH", "MEDIUM"]


class CouncilRequest(BaseModel):
    model: CouncilModel = "gemini-4-hydrogen"
    platform: CouncilPlatform = "tiktok"
    thinking_level: CouncilThinkingLevel = "HIGH"


class AlgorithmLever(BaseModel):
    name: str
    score_0_100: int = Field(ge=0, le=100)
    verdict: str


class AlgorithmSeat(BaseModel):
    distribution_gate: Literal[
        "NO_GO",
        "200_VIEW_JAIL",
        "NICHE_PUSH",
        "BREAKOUT_CANDIDATE",
    ]
    platform_target: str
    summary: str
    levers: list[AlgorithmLever]
    suppression_risks: list[str]


class AudioForensicItem(BaseModel):
    metric_cited: str
    status: Literal["PASS", "WARN", "FAIL"]
    finding: str
    capcut_param_fix: str


class TimelineForensicItem(BaseModel):
    start_sec: float
    end_sec: float
    metric_cited: str
    finding: str
    capcut_param_fix: str


class EngineerSeat(BaseModel):
    audio_mix_forensics: list[AudioForensicItem]
    pacing_and_rhythm_audit: list[TimelineForensicItem]
    visual_safezone_compliance: list[TimelineForensicItem]


class DoomscrollerThought(BaseModel):
    timestamp_sec: float
    thought: str
    swipe_risk: Literal["LOW", "MEDIUM", "CRITICAL"]


class RewrittenHook(BaseModel):
    angle: str
    spoken_line: str
    on_screen_text: str
    visual_direction: str


class ViewerSeat(BaseModel):
    doomscroller_monologue: list[DoomscrollerThought]
    rewritten_hooks: list[RewrittenHook]


class CutOrder(BaseModel):
    id: str
    priority: Literal["P0_BLOCKER", "P1_HIGH", "P2_POLISH"]
    command: Literal[
        "DELETE",
        "TRIM",
        "RE_RECORD",
        "REPLACE_BROLL",
        "SPEED_RAMP",
        "PUNCH_IN",
        "RE_FRAME",
        "FIX_AUDIO",
        "MOVE_CAPTION",
    ]
    target_layer: Literal["visual", "audio", "pacing", "caption", "hook"]
    start_sec: float
    end_sec: float
    title: str
    why_it_hurts: str
    exact_capcut_action: str


class CouncilAuditResult(BaseModel):
    clearance_status: Literal["NO_GO", "CAUTION", "CLEARED"]
    clearance_headline: str
    overall_publish_score: int = Field(ge=0, le=100)
    algorithm_seat: AlgorithmSeat
    engineer_seat: EngineerSeat
    viewer_seat: ViewerSeat
    cut_orders: list[CutOrder]


_META_DIRECTIVE = """# COUNCIL ORCHESTRATION DIRECTIVE
You are convening the 3-Seat Pre-Publish Review Council simultaneously:
1. Seat 1 — Platform Ranking & Distribution Algorithm Simulator
2. Seat 2 — Senior Broadcast & CapCut Post-Production Engineer
3. Seat 3 — 11 PM Doomscroller & Ruthless Short-Form Lead Editor

STRICT OUTPUT RULES:
- Return ONLY valid JSON strictly matching the `CouncilAuditResult` schema.
- Cross-examine the attached video frames AND synchronized audio against the Layer 1–4 telemetry JSON.
- Every Seat 2 engineering finding MUST cite an exact numeric measurement from the telemetry JSON.
- Seat 3 MUST NOT invent fake retention percentage claims (no "+9% lift", etc.).
- Format all spoken timestamps inside text fields as short-form seconds (e.g., `0:04.0` or `0:04.0–0:06.5`).
"""


def load_hidden_council_skills() -> str:
    """Read and concatenate the 3 hidden backend Markdown skill rubrics."""
    sections: list[str] = [_META_DIRECTIVE]
    for filename in SKILL_FILENAMES:
        skill_path = SKILLS_DIR / filename
        if not skill_path.is_file():
            raise FileNotFoundError(f"Missing hidden council skill file: {skill_path}")
        sections.append(skill_path.read_text(encoding="utf-8").strip())
    return "\n\n---\n\n".join(sections)


def _extract_top_hazard_windows(report: FlightReportJSON) -> list[dict[str, float]]:
    """Extract top 3-5 non-overlapping Weibull hazard local maxima windows from Layer 4."""
    curve = report.layer4_psychophysics.survival_curve_1s
    if not curve:
        return []

    max_sec = max(report.input_meta.duration_sec, float(curve[-1].sec + 1))
    cliff_sec = report.layer4_psychophysics.dropoff_cliff_sec

    candidates: list[tuple[bool, bool, float, int, int]] = []
    for i, pt in enumerate(curve):
        prev_h = curve[i - 1].hazard_rate if i > 0 else -1.0
        next_h = curve[i + 1].hazard_rate if i < len(curve) - 1 else -1.0
        is_local_max = pt.hazard_rate >= prev_h and pt.hazard_rate >= next_h
        is_cliff = pt.sec == cliff_sec
        candidates.append((is_cliff, is_local_max, pt.hazard_rate, i, pt.sec))

    candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    target_count = min(5, max(3, int(max_sec // 3.5)))
    windows: list[dict[str, float]] = []

    for _, _, hazard, idx, sec in candidates:
        if len(windows) >= target_count:
            break
        half_span = 0.75 if max_sec <= 5.0 else 1.25
        start_s = round(max(0.0, sec - half_span), 2)
        end_s = round(min(max_sec, max(start_s + 1.5, sec + half_span)), 2)
        if any(not (end_s <= w["start_sec"] + 0.25 or start_s >= w["end_sec"] - 0.25) for w in windows):
            continue

        pts = [p for p in curve if int(start_s) <= p.sec <= int(end_s) + 1] or [curve[idx]]
        avg_sal = sum(max(0.0, min(1.0, 1.0 - p.gaze_entropy)) for p in pts) / len(pts)
        windows.append(
            {
                "start_sec": start_s,
                "end_sec": end_s,
                "hazard_spike": round(float(hazard), 4),
                "avg_saliency": round(float(avg_sal), 3),
            }
        )

    windows.sort(key=lambda w: w["start_sec"])
    return windows


def build_telemetry_dossier(report: FlightReportJSON, platform: str) -> dict[str, Any]:
    """Assemble compact, complete Layer 1-4 telemetry JSON for Gemini Council grounding."""
    meta = report.input_meta
    l1 = report.layer1_hygiene
    l2 = report.layer2_sensory
    l3 = report.layer3_cognitive
    l4 = report.layer4_psychophysics

    safezone_collisions = [
        {
            "code": d.code,
            "severity": d.severity,
            "start_sec": d.start_sec,
            "end_sec": d.end_sec,
            "detail": d.detail,
        }
        for d in report.diagnostics
        if d.code in ("SAFEZONE_CAPTION_OCCLUSION", "FACE_SAFEZONE_CLIP", "INTERNAL_LETTERBOX_BARS")
    ]

    word_sample = [
        {"w": w.word, "t0": round(w.start_sec, 2), "t1": round(w.end_sec, 2)}
        for w in l3.asr.words[:80]
    ]

    return {
        "target_platform": platform,
        "content_archetype": report.content_archetype,
        "input_meta": {
            "filename": meta.filename,
            "duration_sec": meta.duration_sec,
            "width": meta.width,
            "height": meta.height,
            "fps": meta.fps,
            "is_vfr": meta.is_vfr,
            "codec": meta.codec,
            "color_primaries": meta.color_primaries,
            "color_transfer": meta.color_transfer,
            "bitrate_mbps": meta.bitrate_mbps,
        },
        "layer1_hygiene": {
            "score": l1.score,
            "status": l1.status,
            "audio_metrics": l1.audio_metrics.model_dump(),
            "safezone_summary": l1.safezone_summary.model_dump(),
            "safezone_collisions": safezone_collisions,
            "ocr_sample": [
                {"t": o.time_sec, "text": o.text, "in_safe_zone": o.in_safe_zone}
                for o in l1.ocr_timeline[:20]
            ],
        },
        "layer2_sensory": {
            "cuts_per_minute": l2.cuts_per_minute,
            "shot_cut_timestamps": [c.time_sec for c in l2.shot_cuts[:35]],
            "cut_audio_sync_score": l2.cut_audio_sync_score,
            "mean_subject_motion": l2.mean_subject_motion,
            "mean_camera_shake": l2.mean_camera_shake,
            "dead_air_spans": [
                {"start_sec": s.start_sec, "end_sec": s.end_sec, "is_intro": s.is_intro}
                for s in l2.dead_air_spans
            ],
        },
        "layer3_cognitive": {
            "asr": {
                "is_speech_driven": l3.asr.is_speech_driven,
                "detected_language": l3.asr.detected_language,
                "word_count": l3.asr.word_count,
                "speech_coverage_ratio": l3.asr.speech_coverage_ratio,
                "mean_wpm": l3.asr.mean_wpm,
                "speech_onset_sec": l3.asr.speech_onset_sec,
                "transcript_text": l3.asr.transcript_text,
                "words_timestamped": word_sample,
            },
            "prosody": {
                "voiced_frame_ratio": l3.prosody.voiced_frame_ratio,
                "median_f0_hz": l3.prosody.median_f0_hz,
                "pitch_std_semitones": l3.prosody.pitch_std_semitones,
                "prosody_score": l3.prosody.prosody_score,
                "expressiveness_label": l3.prosody.expressiveness_label,
            },
            "cognitive_load": {
                "mean_cli": l3.cognitive_load.mean_cli,
                "peak_cli": l3.cognitive_load.peak_cli,
                "overload_seconds": l3.cognitive_load.overload_seconds,
                "max_words_on_screen": l3.cognitive_load.max_words_on_screen,
                "mean_asr_ocr_sync": l3.cognitive_load.mean_asr_ocr_sync,
            },
            "narrative": {
                "cohort_status": l3.narrative.cohort_status,
                "cohort_score": l3.narrative.cohort_score,
                "inferred_3s_cohort_topics": l3.narrative.inferred_3s_cohort_topics,
                "domain_token_count_0_5s": l3.narrative.domain_token_count_0_5s,
                "hook_score": l3.narrative.hook_score,
                "hook_patterns_matched": l3.narrative.hook_patterns_matched,
                "throat_clearing_detected": l3.narrative.throat_clearing_detected,
                "escalation_score": l3.narrative.escalation_score,
                "premature_payoff_detected": l3.narrative.premature_payoff_detected,
            },
        },
        "layer4_psychophysics": {
            "thumbstop_3s_pct": l4.thumbstop_3s_pct,
            "dropoff_cliff_sec": l4.dropoff_cliff_sec,
            "dropoff_cliff_drop_pct": l4.dropoff_cliff_drop_pct,
            "dropoff_cliff_reason": l4.dropoff_cliff_reason,
            "gaze_lock_score": l4.gaze_lock_score,
            "mean_gaze_entropy": l4.mean_gaze_entropy,
            "saccadic_jumps": [j.model_dump() for j in l4.saccadic_jumps[:10]],
            "mean_d_kl_surprise": l4.mean_d_kl_surprise,
            "habituation_decay_seconds": l4.habituation_decay_seconds,
            "av_mutual_corr_rho": l4.av_mutual_corr_rho,
            "av_optimal_lag_ms": l4.av_optimal_lag_ms,
            "ghosting_risk_flags": l4.ghosting_risk_flags,
            "top_hazard_windows": _extract_top_hazard_windows(report),
        },
        "deterministic_diagnostics": [
            {
                "code": d.code,
                "severity": d.severity,
                "start_sec": d.start_sec,
                "end_sec": d.end_sec,
                "title": d.title,
            }
            for d in report.diagnostics
        ],
    }


def transcode_480p_proxy(video_path: Path) -> Path:
    """Transcode source video into a lightweight <5MB 480p proxy MP4 in temp dir."""
    ffmpeg = resolve_binary("ffmpeg")
    proxy_path = Path(tempfile.gettempdir()) / f"pulsescope_proxy_{uuid.uuid4().hex[:12]}.mp4"
    cmd = [
        str(ffmpeg),
        "-y",
        "-nostdin",
        "-threads",
        str(DEFAULT_THREADS),
        "-v",
        "error",
        "-i",
        str(video_path),
        "-vf",
        "scale=-2:480",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "28",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(proxy_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=90)
    if res.returncode != 0 or not proxy_path.is_file() or proxy_path.stat().st_size == 0:
        proxy_path.unlink(missing_ok=True)
        raise RuntimeError(f"480p proxy transcode failed: {res.stderr.strip()}")
    return proxy_path


def _extract_file_state_name(file_obj: Any) -> str:
    state = getattr(file_obj, "state", None)
    if state is None:
        return ""
    name = getattr(state, "name", None)
    if name:
        return str(name).upper()
    return str(state).split(".")[-1].upper()


def run_ai_council(
    *,
    api_key: str,
    video_path: Path,
    report: FlightReportJSON,
    request: CouncilRequest,
    on_progress: Callable[[str], None] | None = None,
) -> CouncilAuditResult:
    """Execute the server-orchestrated 3-Seat Review Council synchronously."""
    clean_key = api_key.strip()
    if not clean_key:
        raise HTTPException(status_code=400, detail="Missing X-Gemini-Api-Key header.")
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Source video for this job is no longer available.")

    merged_skills = load_hidden_council_skills()
    dossier = build_telemetry_dossier(report, request.platform)
    duration_sec = float(report.input_meta.duration_sec or 0.0)
    sample_fps = 2.0 if duration_sec <= 60.0 else 1.0

    proxy_path: Path | None = None
    uploaded: Any = None
    client: genai.Client | None = None

    try:
        if on_progress:
            on_progress("Encoding 480p proxy...")
        proxy_path = transcode_480p_proxy(video_path)

        client = genai.Client(api_key=clean_key)

        if on_progress:
            on_progress("Uploading to Gemini...")
        uploaded = client.files.upload(file=str(proxy_path))
        uploaded_name = getattr(uploaded, "name", None)
        if not uploaded_name:
            raise HTTPException(status_code=502, detail="Gemini file upload did not return a file name.")

        if on_progress:
            on_progress(f"Indexing video at {int(sample_fps)}fps...")

        active_file = uploaded
        attempts = 0
        while _extract_file_state_name(active_file) != "ACTIVE":
            state_name = _extract_file_state_name(active_file)
            if state_name == "FAILED":
                err_obj = getattr(active_file, "error", None)
                err_msg = getattr(err_obj, "message", None) or "Gemini failed to process the 480p proxy video."
                raise HTTPException(status_code=502, detail=str(err_msg))
            if attempts >= 45:
                raise HTTPException(
                    status_code=504,
                    detail="Timed out waiting for Gemini to index the 480p video proxy (90s).",
                )
            attempts += 1
            time.sleep(2.0)
            active_file = client.files.get(name=uploaded_name)

        file_uri = getattr(active_file, "uri", None)
        if not file_uri:
            raise HTTPException(status_code=502, detail="Gemini file became ACTIVE without a file URI.")

        if on_progress:
            on_progress("Convening 3-Seat Council (Algorithm + Engineer + Editor)...")

        video_part = types.Part(
            file_data=types.FileData(file_uri=file_uri, mime_type="video/mp4"),
            video_metadata=types.VideoMetadata(fps=sample_fps),
        )
        prompt_text = (
            "Convene the 3-Seat Pre-Publish Review Council for this short-form video.\n"
            "Target platform: "
            f"{request.platform}\n\n"
            "Attached Layer 1–4 Deterministic Telemetry Dossier (JSON):\n"
            f"{json.dumps(dossier, ensure_ascii=False)}"
        )

        # CRITICAL: Do NOT pass temperature, top_p, top_k, thinking_budget, or max_output_tokens
        config = types.GenerateContentConfig(
            system_instruction=merged_skills,
            response_mime_type="application/json",
            response_schema=CouncilAuditResult,
            thinking_config=types.ThinkingConfig(thinking_level=request.thinking_level),
        )

        response = client.models.generate_content(
            model=request.model,
            contents=[video_part, prompt_text],
            config=config,
        )

        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise HTTPException(status_code=502, detail="Gemini Council returned an empty response.")

        result = CouncilAuditResult.model_validate_json(raw_text)
        if on_progress:
            on_progress("Complete")
        return result
    finally:
        if proxy_path is not None:
            try:
                proxy_path.unlink(missing_ok=True)
            except OSError:
                pass
        if client is not None and uploaded is not None:
            uploaded_name = getattr(uploaded, "name", None)
            if uploaded_name:
                try:
                    client.files.delete(name=uploaded_name)
                except Exception:
                    pass
