"""Layer 1A: FFprobe stream inspection and CapCut export trap detection."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from pulsescope.config import (
    DEFAULT_THREADS,
    FAKE_4K_MIN_HEIGHT,
    FAKE_60FPS_DUP_LUMA_THRESHOLD,
    FAKE_60FPS_DUP_RATIO_THRESHOLD,
    FAKE_60FPS_MIN_FPS,
    HDR_PRIMARIES,
    HDR_TRANSFERS,
    MAX_PROTOTYPE_DURATION_HARD_SEC,
    MAX_PROTOTYPE_DURATION_WARN_SEC,
    MAX_SAFE_BITRATE_MBPS,
    MIN_HD_HEIGHT,
    MIN_HD_WIDTH,
    VERTICAL_ASPECT_TARGET,
    VERTICAL_ASPECT_TOLERANCE,
    VFR_FPS_DELTA_THRESHOLD,
)
from pulsescope.schemas.common import DiagnosticEvent, PlatformPreset
from pulsescope.schemas.phase1_models import InputMeta
from pulsescope.utils.ffmpeg_runner import (
    parse_fraction,
    resolve_binary,
    run_ffprobe_json,
    stream_video_frames,
)
from pulsescope.utils.timecode import seconds_to_capcut_tc


def _extract_rotation_degrees(vstream: dict[str, Any]) -> int:
    """Return absolute display rotation (0, 90, 180, 270) from stream metadata."""
    tags = vstream.get("tags") or {}
    if "rotate" in tags:
        try:
            return abs(int(float(tags["rotate"]))) % 360
        except (TypeError, ValueError):
            pass
    for sd in vstream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return abs(int(float(sd["rotation"]))) % 360
            except (TypeError, ValueError):
                pass
    return 0


def _detect_pts_vfr(video_path: Path) -> bool:
    """Inspect packet PTS deltas in the first 5s to catch subtle VFR files."""
    ffprobe = resolve_binary("ffprobe")
    cmd = [
        str(ffprobe),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "packet=pts_time",
        "-read_intervals",
        "%+5",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not res.stdout.strip():
        return False
    try:
        packets = json.loads(res.stdout).get("packets") or []
    except json.JSONDecodeError:
        return False

    pts_vals: list[float] = []
    for pkt in packets:
        raw = pkt.get("pts_time")
        if raw is not None and raw != "N/A":
            try:
                pts_vals.append(float(raw))
            except ValueError:
                pass
    if len(pts_vals) < 12:
        return False

    pts_vals.sort()
    deltas = np.diff(np.asarray(pts_vals, dtype=np.float64))
    deltas = deltas[deltas > 1e-4]
    if deltas.size < 10:
        return False
    med = float(np.median(deltas))
    if med <= 1e-4:
        return False
    p10 = float(np.percentile(deltas, 10))
    p90 = float(np.percentile(deltas, 90))
    cv = float(np.std(deltas) / med)
    return cv > 0.12 and (p90 / max(p10, 1e-4)) > 1.35


def _check_fake_60fps(video_path: Path, fps: float, duration_sec: float) -> tuple[bool, float]:
    """Detect 30fps footage re-exported at 60fps via consecutive duplicate frames."""
    if fps < FAKE_60FPS_MIN_FPS or duration_sec < 1.5:
        return False, 0.0
    sample_dur = min(5.0, duration_sec)
    prev_gray: np.ndarray | None = None
    total_pairs = 0
    dup_pairs = 0
    for _, _, frame in stream_video_frames(
        video_path,
        width=180,
        height=320,
        fps=None,
        pix_fmt="gray",
        start_sec=0.0,
        duration_sec=sample_dur,
        max_frames=300,
    ):
        if prev_gray is not None:
            diff = float(np.mean(np.abs(frame.astype(np.float32) - prev_gray.astype(np.float32))))
            total_pairs += 1
            if diff < FAKE_60FPS_DUP_LUMA_THRESHOLD:
                dup_pairs += 1
        prev_gray = frame
    if total_pairs < 20:
        return False, 0.0
    ratio = dup_pairs / float(total_pairs)
    return ratio >= FAKE_60FPS_DUP_RATIO_THRESHOLD, round(ratio, 3)


def _check_fake_4k_optical_detail(video_path: Path, width: int, height: int) -> bool:
    """Compare native vs down-up-sampled Laplacian variance on 3 frames for fake 4K."""
    if height < FAKE_4K_MIN_HEIGHT:
        return False
    ratios: list[float] = []
    # Cap decode size at 1080x1920 vs 540x960 to stay well within low-RAM ceiling
    probe_w, probe_h = min(width, 1080), min(height, 1920)
    for _, _, gray in stream_video_frames(
        video_path,
        width=probe_w,
        height=probe_h,
        fps=0.5,
        pix_fmt="gray",
        start_sec=0.5,
        duration_sec=5.0,
        max_frames=3,
    ):
        lap_hi = float(cv2.Laplacian(gray, cv2.CV_32F).var())
        down = cv2.resize(gray, (360, 640), interpolation=cv2.INTER_AREA)
        up = cv2.resize(down, (probe_w, probe_h), interpolation=cv2.INTER_LINEAR)
        lap_lo = float(cv2.Laplacian(up, cv2.CV_32F).var())
        if lap_lo > 1.0:
            ratios.append(lap_hi / lap_lo)
    if not ratios:
        return False
    # True 4K/sharp detail retains significantly more high-freq variance than a 360p roundtrip
    return float(np.median(ratios)) < 1.25


def inspect_stream(
    video_path: Path,
    platform_preset: PlatformPreset = "universal_capcut",
    display_filename: str | None = None,
) -> tuple[InputMeta, list[DiagnosticEvent]]:
    """Run ffprobe stream inspection and emit CapCut export hygiene diagnostics."""
    probe = run_ffprobe_json(video_path)
    streams = probe.get("streams") or []
    fmt = probe.get("format") or {}

    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if vstream is None:
        raise ValueError(f"No video stream found in {video_path}")

    raw_w = int(vstream.get("width") or 0)
    raw_h = int(vstream.get("height") or 0)
    rot = _extract_rotation_degrees(vstream)
    width, height = (raw_h, raw_w) if rot in (90, 270) else (raw_w, raw_h)

    duration_sec = float(fmt.get("duration") or vstream.get("duration") or 0.0)
    if duration_sec <= 0.0:
        raise ValueError(f"Invalid or zero video duration in {video_path}")
    if duration_sec > MAX_PROTOTYPE_DURATION_HARD_SEC:
        raise ValueError(
            f"Video duration {duration_sec:.1f}s exceeds hard prototype cap of "
            f"{MAX_PROTOTYPE_DURATION_HARD_SEC:.0f}s."
        )

    r_fps = parse_fraction(vstream.get("r_frame_rate"), default=30.0)
    avg_fps = parse_fraction(vstream.get("avg_frame_rate"), default=r_fps)
    fps = avg_fps if avg_fps > 0.0 else (r_fps if r_fps > 0.0 else 30.0)

    is_vfr = abs(r_fps - avg_fps) > VFR_FPS_DELTA_THRESHOLD
    if not is_vfr:
        is_vfr = _detect_pts_vfr(video_path)

    codec = str(vstream.get("codec_name") or "unknown").lower()
    color_primaries = str(vstream.get("color_primaries") or "unknown").lower()
    color_transfer = str(vstream.get("color_transfer") or "unknown").lower()
    color_space = str(vstream.get("color_space") or "unknown").lower()
    side_data_blob = json.dumps(vstream.get("side_data_list") or []).lower()

    raw_br = vstream.get("bit_rate") or fmt.get("bit_rate")
    if raw_br and str(raw_br).isdigit():
        bitrate_mbps = round(float(raw_br) / 1_000_000.0, 2)
    else:
        file_bits = float(video_path.stat().st_size) * 8.0
        bitrate_mbps = round(file_bits / (duration_sec * 1_000_000.0), 2)

    meta = InputMeta(
        filename=display_filename or video_path.name,
        duration_sec=round(duration_sec, 3),
        width=width,
        height=height,
        fps=round(fps, 3),
        is_vfr=is_vfr,
        codec=codec,
        color_primaries=color_primaries,
        color_transfer=color_transfer,
        bitrate_mbps=bitrate_mbps,
        platform_preset=platform_preset,
    )

    diagnostics: list[DiagnosticEvent] = []
    tc_start = seconds_to_capcut_tc(0.0, fps)
    tc_end = seconds_to_capcut_tc(duration_sec, fps)

    # 1. Aspect ratio (9:16 vertical)
    if height > 0:
        aspect = width / float(height)
        if abs(aspect - VERTICAL_ASPECT_TARGET) > VERTICAL_ASPECT_TOLERANCE:
            diagnostics.append(
                DiagnosticEvent(
                    code="ASPECT_NOT_VERTICAL",
                    layer="layer1_hygiene",
                    severity="CRITICAL",
                    title="Your video isn't full-screen vertical (9:16)",
                    detail=(
                        f"Your export is {width}x{height} instead of full vertical 9:16. "
                        "TikTok, Reels, and Shorts shrink non-vertical videos with big black bars."
                    ),
                    start_sec=0.0,
                    end_sec=round(duration_sec, 3),
                    capcut_tc_in=tc_start,
                    capcut_tc_out=tc_end,
                    capcut_action_recipe=(
                        "In CapCut: Click the 'Ratio' button directly below the video preview -> "
                        "choose '9:16' and scale your clip up to fill the screen."
                    ),
                    metrics={"width": width, "height": height, "aspect": round(aspect, 4)},
                )
            )

    # 2. CapCut Smart HDR / Rec.2020 trap
    is_hdr = (
        color_primaries in HDR_PRIMARIES
        or color_transfer in HDR_TRANSFERS
        or "bt2020" in color_space
        or "dolby" in side_data_blob
        or "dovi" in side_data_blob
    )
    if is_hdr:
        diagnostics.append(
            DiagnosticEvent(
                code="CAPCUT_SMART_HDR_TRAP",
                layer="layer1_hygiene",
                severity="CRITICAL",
                title="Smart HDR is ON — Instagram & TikTok may wash out your colors",
                detail=(
                    "Your export uses HDR color instead of standard mobile color. "
                    "Instagram Reels often turns HDR uploads gray, dull, or overly bright."
                ),
                start_sec=0.0,
                end_sec=round(duration_sec, 3),
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Click 'Modify' (Details panel) -> Color Space -> pick 'SDR - Rec.709'. "
                    "In Export settings, turn OFF 'Smart HDR' before exporting."
                ),
                metrics={
                    "color_primaries": color_primaries,
                    "color_transfer": color_transfer,
                    "color_space": color_space,
                },
            )
        )

    # 3. Variable Framerate (VFR) lip-sync drift
    if is_vfr:
        diagnostics.append(
            DiagnosticEvent(
                code="VARIABLE_FRAMERATE_DRIFT",
                layer="layer1_hygiene",
                severity="CRITICAL",
                title="Uneven frame speed may push your audio out of sync",
                detail=(
                    "Your file's frame timing fluctuates (common with screen recordings and raw phone clips). "
                    "Uploading it as-is can make your voice fall behind your lips after processing."
                ),
                start_sec=0.0,
                end_sec=round(duration_sec, 3),
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Open Export -> Frame rate -> lock it to '30fps' "
                    "(or '60fps' if filmed at 60fps) and re-export."
                ),
                metrics={"r_fps": round(r_fps, 3), "avg_fps": round(avg_fps, 3)},
            )
        )

    # 4. Fake 60fps interpolation (30fps exported as 60fps)
    is_fake_60, dup_ratio = _check_fake_60fps(video_path, fps, duration_sec)
    if is_fake_60:
        diagnostics.append(
            DiagnosticEvent(
                code="FAKE_60FPS_INTERPOLATION",
                layer="layer1_hygiene",
                severity="WARN",
                title="Exported at 60fps from 30fps footage (wastes video clarity)",
                detail=(
                    "Half the frames are duplicates, forcing TikTok and Reels to compress your actual footage harder."
                ),
                start_sec=0.0,
                end_sec=round(min(5.0, duration_sec), 3),
                capcut_tc_in=tc_start,
                capcut_tc_out=seconds_to_capcut_tc(min(5.0, duration_sec), fps),
                capcut_action_recipe=(
                    "In CapCut Export: Switch Frame rate from 60fps down to '30fps' to match your original footage."
                ),
                metrics={"fps": round(fps, 2), "duplicate_frame_ratio": dup_ratio},
            )
        )

    # 5. Fake 4K upscale or over-bitrate bloat
    is_fake_4k = _check_fake_4k_optical_detail(video_path, width, height)
    if is_fake_4k or bitrate_mbps > MAX_SAFE_BITRATE_MBPS:
        diagnostics.append(
            DiagnosticEvent(
                code="FAKE_4K_UPSCALE_BLOAT",
                layer="layer1_hygiene",
                severity="WARN",
                title="Oversized 4K / heavy file may trigger blurry re-compression",
                detail=(
                    f"Your file ({width}x{height}) exceeds platform upload sweet spots, "
                    "causing TikTok and Reels to crush it into a softer, blockier stream."
                ),
                start_sec=0.0,
                end_sec=round(duration_sec, 3),
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut Export: Set Resolution to '1080p', Codec to 'H.264', and Bitrate to 'Recommended'."
                ),
                metrics={
                    "width": width,
                    "height": height,
                    "bitrate_mbps": bitrate_mbps,
                    "soft_4k_detected": is_fake_4k,
                },
            )
        )

    # 6. Low resolution (<1080p)
    if width < MIN_HD_WIDTH or height < MIN_HD_HEIGHT:
        diagnostics.append(
            DiagnosticEvent(
                code="LOW_RESOLUTION_SOFT",
                layer="layer1_hygiene",
                severity="WARN",
                title="Video quality is below crisp 1080p HD",
                detail=(
                    f"Exported at {width}x{height} instead of standard 1080p, so captions and faces look soft on modern phone screens."
                ),
                start_sec=0.0,
                end_sec=round(duration_sec, 3),
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut Export: Change Resolution from 720p/480p up to '1080p'."
                ),
                metrics={"width": width, "height": height},
            )
        )

    # 7. Duration advisory
    if duration_sec > MAX_PROTOTYPE_DURATION_WARN_SEC:
        diagnostics.append(
            DiagnosticEvent(
                code="DURATION_OUT_OF_BOUNDS",
                layer="layer1_hygiene",
                severity="WARN",
                title="Longer than 90 seconds (harder to hold full watch time)",
                detail=(
                    f"Your edit runs {duration_sec:.0f}s. Tightening slow sections or splitting into Part 1 / Part 2 helps more viewers finish."
                ),
                start_sec=0.0,
                end_sec=round(duration_sec, 3),
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Trim any slow setup or split into a tight Part 1 / Part 2 under 60–90 seconds."
                ),
                metrics={"duration_sec": round(duration_sec, 2)},
            )
        )

    return meta, diagnostics
