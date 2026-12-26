"""Layer 1C: 2fps YuNet face + WinRT/CV2 OCR safe-zone, letterbox, CapCut end-slate & loop gate."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from rapidfuzz import fuzz
from scipy.io import wavfile

from pulsescope.config import (
    BLACK_FRAME_LUMA_THRESHOLD,
    CAPTION_OCCLUSION_THRESHOLD,
    ENDSLATE_DARK_LUMA_THRESHOLD,
    FACE_OCCLUSION_MIN_DURATION_SEC,
    FACE_OCCLUSION_THRESHOLD,
    FREEZE_DIFF_THRESHOLD,
    FREEZE_MIN_DURATION_SEC,
    SAFEZONE_PRESETS,
    SAFEZONE_SAMPLE_FPS,
    SAFEZONE_WORK_H,
    SAFEZONE_WORK_W,
    VERTICAL_ASPECT_TARGET,
    VERTICAL_ASPECT_TOLERANCE,
    WATERMARK_KEYWORDS,
    YUNET_MODEL_PATH,
)
from pulsescope.schemas.common import BoundingBoxNorm, DiagnosticEvent, PlatformPreset
from pulsescope.schemas.phase1_models import (
    InputMeta,
    OCRFrameObservation,
    SafeZoneSummary,
)
from pulsescope.utils.ffmpeg_runner import stream_video_frames
from pulsescope.utils.timecode import seconds_to_capcut_tc

# Unicode-aware alphanumeric word extraction (supports Latin/French accents, Arabic, Spanish, etc.)
_RE_UNICODE_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _extract_unicode_words(text: str) -> list[str]:
    return _RE_UNICODE_WORD.findall(text)


def _is_meaningful_ocr_line(text: str) -> bool:
    """Reject geometric background hallucinations like 'o o o o' or single stray glyphs."""
    words = _extract_unicode_words(text)
    if not words:
        return False
    joined = "".join(words)
    if len(joined) < 2:
        return False
    # Reject lines composed strictly of 1-character glyphs (e.g., repeated grid squares 'o o o o')
    if all(len(w) == 1 for w in words):
        return False
    return True


@dataclass
class _OCRBox:
    text: str
    bbox_norm: BoundingBoxNorm


class OfflineOCREngine:
    """Zero-bloat, zero-socket offline OCR using Windows WinRT OcrEngine with strict CV2 fallback."""

    def __init__(self) -> None:
        self._primary_engine = None
        self._fallback_engines: list = []
        self._language_tags: list[str] = []
        self._winrt_ready = False
        self._init_winrt()

    @property
    def language_tags(self) -> list[str]:
        return list(self._language_tags)

    def _init_winrt(self) -> None:
        try:
            from winrt.windows.media.ocr import OcrEngine

            primary = OcrEngine.try_create_from_user_profile_languages()
            # winrt-Windows.Media.Ocr >= 2.0 exposes property `available_recognizer_languages`
            avail_attr = getattr(OcrEngine, "available_recognizer_languages", None)
            if avail_attr is None:
                avail_fn = getattr(OcrEngine, "get_available_recognizer_languages", None)
                langs = list(avail_fn()) if callable(avail_fn) else []
            else:
                langs = list(avail_attr)

            created_by_tag: dict[str, object] = {}
            if primary is not None:
                tag = primary.recognizer_language.language_tag
                created_by_tag[tag.lower()] = primary

            # Initialize available preferred languages (en, fr, ar, es)
            for lang in langs:
                tag = lang.language_tag
                t_low = tag.lower()
                if t_low in created_by_tag:
                    continue
                if any(t_low.startswith(prefix) for prefix in ("en", "fr", "ar", "es")):
                    eng = OcrEngine.try_create_from_language(lang)
                    if eng is not None:
                        created_by_tag[t_low] = eng

            if not created_by_tag and langs:
                eng = OcrEngine.try_create_from_language(langs[0])
                if eng is not None:
                    created_by_tag[langs[0].language_tag.lower()] = eng

            if created_by_tag:
                if primary is not None:
                    p_key = primary.recognizer_language.language_tag.lower()
                    self._primary_engine = primary
                    self._language_tags = [p_key] + [k for k in created_by_tag if k != p_key]
                else:
                    ordered = list(created_by_tag.items())
                    p_key = ordered[0][0]
                    self._primary_engine = ordered[0][1]
                    self._language_tags = [k for k, _ in ordered]

                # Only run non-Latin secondary engines (e.g. Arabic) as per-frame fallbacks when
                # primary is Latin (en/fr/es already share Latin glyph coverage — avoids 3x latency).
                primary_is_latin = any(p_key.startswith(p) for p in ("en", "fr", "es", "de", "it", "pt"))
                self._fallback_engines = [
                    eng
                    for k, eng in created_by_tag.items()
                    if k != p_key
                    and (not primary_is_latin or not any(k.startswith(p) for p in ("en", "fr", "es", "de", "it", "pt")))
                ]
                self._winrt_ready = True
        except Exception:
            self._winrt_ready = False

    def close(self) -> None:
        self._primary_engine = None
        self._fallback_engines.clear()

    def _recognize_with_engine(self, engine, bgr: np.ndarray) -> list[_OCRBox]:
        """Execute WinRT recognize_async via native IAsyncOperation completion (zero asyncio/sockets)."""
        if engine is None:
            return []
        try:
            from winrt.windows.graphics.imaging import (
                BitmapAlphaMode,
                BitmapPixelFormat,
                SoftwareBitmap,
            )
            from winrt.windows.storage.streams import DataWriter

            h, w = bgr.shape[:2]
            bgra = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2BGRA))
            writer = DataWriter()
            writer.write_bytes(bgra.tobytes())
            ibuf = writer.detach_buffer()
            bmp = SoftwareBitmap.create_copy_from_buffer(
                ibuf, BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED
            )
            ev = threading.Event()
            op = engine.recognize_async(bmp)
            op.completed = lambda _op, _status: ev.set()
            if int(op.status) != 0:
                ev.set()
            if not ev.wait(timeout=4.0) or int(op.status) != 1:
                return []
            res = op.get_results()
            boxes: list[_OCRBox] = []
            for line in res.lines:
                text = (line.text or "").strip()
                if not text or not _is_meaningful_ocr_line(text):
                    continue
                words = list(line.words)
                if not words:
                    continue
                x1 = min(float(wd.bounding_rect.x) for wd in words)
                y1 = min(float(wd.bounding_rect.y) for wd in words)
                x2 = max(float(wd.bounding_rect.x + wd.bounding_rect.width) for wd in words)
                y2 = max(float(wd.bounding_rect.y + wd.bounding_rect.height) for wd in words)
                bbox = (
                    max(0.0, min(1.0, x1 / w)),
                    max(0.0, min(1.0, y1 / h)),
                    max(0.0, min(1.0, x2 / w)),
                    max(0.0, min(1.0, y2 / h)),
                )
                boxes.append(_OCRBox(text=text, bbox_norm=bbox))
            return boxes
        except Exception:
            return []

    def recognize_frame(self, bgr: np.ndarray) -> list[_OCRBox]:
        """Run multi-language WinRT OCR on a 360x640 frame; fallback to strict CV2 only if WinRT absent."""
        if self._winrt_ready and self._primary_engine is not None:
            boxes = self._recognize_with_engine(self._primary_engine, bgr)
            if not boxes:
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                has_text_band = _has_high_contrast_text_band(gray)
                # Retry inverted contrast on dark frames (white/neon captions & CapCut ending)
                if has_text_band and float(np.mean(gray)) < 90.0 and float(np.percentile(gray, 98)) > 155.0:
                    boxes = self._recognize_with_engine(self._primary_engine, cv2.bitwise_not(bgr))
                if not boxes and has_text_band and self._fallback_engines:
                    for fb_eng in self._fallback_engines:
                        boxes = self._recognize_with_engine(fb_eng, bgr)
                        if boxes:
                            break
            return boxes

        # WinRT unavailable (non-Windows host): strict high-contrast morphological text detector
        return _detect_cv2_text_regions_fallback(bgr)


def _has_high_contrast_text_band(gray: np.ndarray) -> bool:
    """Fast (<1ms) contrast + fine stroke edge check before invoking secondary OCR retries."""
    p95 = float(np.percentile(gray, 95))
    p10 = float(np.percentile(gray, 10))
    if (p95 - p10) < 110.0:
        return False
    # Check for fine horizontal gradient clusters characteristic of glyphs (not smooth circles/gradients)
    dx = cv2.Sobel(gray, cv2.CV_16S, 1, 0, ksize=3)
    strong_edges = float(np.mean(np.abs(dx) > 120))
    return strong_edges >= 0.008


def _detect_cv2_text_regions_fallback(bgr: np.ndarray) -> list[_OCRBox]:
    """Strict bimodal high-contrast stroke-group fallback when WinRT OCR is unavailable."""
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    kernel_grad = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    grad = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, kernel_grad)
    _, bw = cv2.threshold(grad, 58, 255, cv2.THRESH_BINARY)
    kernel_conn = cv2.getStructuringElement(cv2.MORPH_RECT, (14, 3))
    connected = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, kernel_conn)
    contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    results: list[_OCRBox] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        if cw < 42 or ch < 12 or ch > int(h * 0.14):
            continue
        aspect = cw / float(max(1, ch))
        if aspect < 2.0 or aspect > 14.0:
            continue
        roi_bw = bw[y : y + ch, x : x + cw]
        density = float(np.count_nonzero(roi_bw)) / float(max(1, cw * ch))
        if not (0.26 <= density <= 0.72):
            continue
        # Require crisp bimodal text contrast (prevents car plastics/dashboards firing false positives)
        roi_gray = gray[y : y + ch, x : x + cw]
        p90 = float(np.percentile(roi_gray, 90))
        p10 = float(np.percentile(roi_gray, 10))
        if (p90 - p10) < 95.0:
            continue
        results.append(
            _OCRBox(
                text="[VISUAL_TEXT]",
                bbox_norm=(x / w, y / h, (x + cw) / w, (y + ch) / h),
            )
        )
    return results


def _filter_temporally_persistent_fallback_boxes(
    prev_boxes: list[_OCRBox],
    cur_boxes: list[_OCRBox],
) -> list[_OCRBox]:
    """Require >=2 consecutive frames persistence for unverified [VISUAL_TEXT] boxes."""
    out: list[_OCRBox] = []
    for bx in cur_boxes:
        if bx.text != "[VISUAL_TEXT]":
            out.append(bx)
            continue
        cx, cy = 0.5 * (bx.bbox_norm[0] + bx.bbox_norm[2]), 0.5 * (bx.bbox_norm[1] + bx.bbox_norm[3])
        matched = any(
            abs(cx - 0.5 * (pb.bbox_norm[0] + pb.bbox_norm[2])) <= 0.08
            and abs(cy - 0.5 * (pb.bbox_norm[1] + pb.bbox_norm[3])) <= 0.06
            for pb in prev_boxes
        )
        if matched:
            out.append(bx)
    return out


def _is_corner_box(bbox: BoundingBoxNorm) -> bool:
    cx = 0.5 * (bbox[0] + bbox[2])
    cy = 0.5 * (bbox[1] + bbox[3])
    return (cx < 0.34 or cx > 0.66) and (cy < 0.18 or cy > 0.82)


def _matches_keyword(text: str, keywords: tuple[str, ...]) -> str | None:
    norm = re.sub(r"[^a-z0-9]+", "", text.lower())
    if len(norm) < 4:
        return None
    for kw in keywords:
        if kw in norm or fuzz.partial_ratio(kw, norm) >= 82:
            return kw
    return None


def _has_internal_letterbox_bars(gray: np.ndarray) -> bool:
    """Detect >12% static uniform dark top/bottom or left/right black bars inside a 9:16 frame."""
    h, w = gray.shape
    bh = max(4, int(h * 0.13))
    bw = max(4, int(w * 0.13))
    center = gray[bh : h - bh, bw : w - bw]
    if center.size == 0:
        return False
    # Center must have active visual content (skip pure black transitions)
    if float(np.mean(center)) < 26.0 or float(np.std(center)) < 11.0:
        return False

    top_strip = gray[:bh, :]
    bot_strip = gray[h - bh :, :]
    top_bot_bars = (
        float(np.mean(top_strip)) < 16.0
        and float(np.std(top_strip)) < 7.5
        and float(np.mean(bot_strip)) < 16.0
        and float(np.std(bot_strip)) < 7.5
    )

    left_strip = gray[:, :bw]
    right_strip = gray[:, w - bw :]
    left_right_bars = (
        float(np.mean(left_strip)) < 16.0
        and float(np.std(left_strip)) < 7.5
        and float(np.mean(right_strip)) < 16.0
        and float(np.std(right_strip)) < 7.5
    )
    return top_bot_bars or left_right_bars


def _compute_audio_loop_continuity(wav_path: Path | None) -> float:
    """Compare RMS energy of first 0.25s and last 0.25s for loop smoothness (0..1)."""
    if wav_path is None or not wav_path.is_file():
        return 0.5
    try:
        sr, data = wavfile.read(str(wav_path))
        if data.size < sr:
            return 0.5
        sig = data.astype(np.float32) / 32768.0
        n = int(sr * 0.25)
        rms_head = float(np.sqrt(np.mean(sig[:n] ** 2) + 1e-12))
        rms_tail = float(np.sqrt(np.mean(sig[-n:] ** 2) + 1e-12))
        db_diff = abs(20.0 * np.log10((rms_head + 1e-6) / (rms_tail + 1e-6)))
        return float(max(0.0, min(1.0, 1.0 - (db_diff / 24.0))))
    except Exception:
        return 0.5


def _inspect_head_tail_loop(
    video_path: Path,
    meta: InputMeta,
    wav_path: Path | None,
) -> tuple[float, float, bool]:
    """Inspect trailing black/freeze defects and head-to-tail loop continuity."""
    head_frame: np.ndarray | None = None
    for _, _, frm in stream_video_frames(
        video_path,
        width=180,
        height=320,
        fps=10.0,
        pix_fmt="bgr24",
        start_sec=0.0,
        duration_sec=0.4,
        max_frames=2,
    ):
        head_frame = frm
        break

    tail_window = min(2.0, meta.duration_sec)
    tail_start = max(0.0, meta.duration_sec - tail_window)
    tail_frames: list[tuple[float, np.ndarray]] = [
        (ts, frm)
        for _, ts, frm in stream_video_frames(
            video_path,
            width=180,
            height=320,
            fps=10.0,
            pix_fmt="bgr24",
            start_sec=tail_start,
            duration_sec=tail_window + 0.2,
            max_frames=25,
        )
    ]

    if not tail_frames:
        return 0.0, 50.0, False

    black_count = 0
    for _, frm in reversed(tail_frames):
        if float(np.mean(cv2.cvtColor(frm, cv2.COLOR_BGR2GRAY))) < BLACK_FRAME_LUMA_THRESHOLD:
            black_count += 1
        else:
            break
    trailing_black_sec = black_count / 10.0

    freeze_count = 0
    for i in range(len(tail_frames) - 1, 0, -1):
        g_curr = cv2.cvtColor(tail_frames[i][1], cv2.COLOR_BGR2GRAY).astype(np.float32)
        g_prev = cv2.cvtColor(tail_frames[i - 1][1], cv2.COLOR_BGR2GRAY).astype(np.float32)
        if float(np.mean(np.abs(g_curr - g_prev))) < FREEZE_DIFF_THRESHOLD:
            freeze_count += 1
        else:
            break
    trailing_freeze_sec = (freeze_count / 10.0) if (freeze_count / 10.0) >= FREEZE_MIN_DURATION_SEC else 0.0

    tail_audio_silent = False
    if wav_path is not None and wav_path.is_file():
        try:
            sr, data = wavfile.read(str(wav_path))
            tail_n = min(data.size, int(sr * max(0.5, trailing_freeze_sec)))
            if tail_n > 0:
                sig = data[-tail_n:].astype(np.float32) / 32768.0
                rms_db = 20.0 * np.log10(float(np.sqrt(np.mean(sig * sig) + 1e-12)))
                tail_audio_silent = rms_db < -45.0
        except Exception:
            pass

    effective_freeze = trailing_freeze_sec if tail_audio_silent else 0.0
    trailing_defect_sec = round(max(trailing_black_sec, effective_freeze), 2)

    last_active = next(
        (
            frm
            for _, frm in reversed(tail_frames)
            if float(np.mean(cv2.cvtColor(frm, cv2.COLOR_BGR2GRAY))) >= BLACK_FRAME_LUMA_THRESHOLD
        ),
        tail_frames[-1][1],
    )
    vis_sim = 0.5
    if head_frame is not None:
        h0 = cv2.calcHist([cv2.cvtColor(head_frame, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
        hn = cv2.calcHist([cv2.cvtColor(last_active, cv2.COLOR_BGR2HSV)], [0, 1], None, [16, 16], [0, 180, 0, 256])
        cv2.normalize(h0, h0, 0, 1, cv2.NORM_MINMAX)
        cv2.normalize(hn, hn, 0, 1, cv2.NORM_MINMAX)
        corr = float(cv2.compareHist(h0, hn, cv2.HISTCMP_CORREL))
        vis_sim = max(0.0, min(1.0, (corr + 1.0) * 0.5))

    aud_sim = _compute_audio_loop_continuity(wav_path)
    loop_score = round((0.70 * vis_sim + 0.30 * aud_sim) * 100.0, 1)
    if trailing_defect_sec >= 0.15:
        loop_score = round(max(0.0, loop_score - 35.0), 1)
    return trailing_defect_sec, loop_score, (trailing_black_sec >= 0.15 or effective_freeze >= FREEZE_MIN_DURATION_SEC)


def evaluate_safezone_preset_diagnostics(
    meta: InputMeta,
    ocr_timeline: list[OCRFrameObservation],
    face_timeline: list[tuple[float, BoundingBoxNorm]],
    preset: PlatformPreset,
) -> tuple[list[OCRFrameObservation], int, int, list[DiagnosticEvent]]:
    """Evaluate caption & face safe-zone collisions for any platform preset in <5ms (zero decode)."""
    safe_box = SAFEZONE_PRESETS[preset]
    platform_label = {
        "tiktok": "TikTok",
        "reels": "Instagram Reels",
        "shorts": "YouTube Shorts",
        "universal_capcut": "TikTok / Reels / Shorts",
    }[preset]

    updated_ocr: list[OCRFrameObservation] = []
    caption_occlusions: list[tuple[float, str, BoundingBoxNorm, float]] = []

    for obs in ocr_timeline:
        occ = safe_box.occluded_fraction(obs.bbox_norm)
        in_safe = occ <= CAPTION_OCCLUSION_THRESHOLD
        updated_ocr.append(obs.model_copy(update={"in_safe_zone": in_safe}))
        if not in_safe:
            caption_occlusions.append((obs.time_sec, obs.text, obs.bbox_norm, occ))

    diagnostics: list[DiagnosticEvent] = []
    caption_collision_count = 0

    if caption_occlusions:
        groups: list[list[tuple[float, str, BoundingBoxNorm, float]]] = [[caption_occlusions[0]]]
        for item in caption_occlusions[1:]:
            if item[0] - groups[-1][-1][0] <= 1.2:
                groups[-1].append(item)
            else:
                groups.append([item])

        for grp in groups:
            g_start = grp[0][0]
            g_end = min(meta.duration_sec, grp[-1][0] + (1.0 / SAFEZONE_SAMPLE_FPS))
            max_occ = max(x[3] for x in grp)
            in_hook = g_start <= 3.0
            has_verified_text = any(x[1] != "[VISUAL_TEXT]" for x in grp)
            # Never flag fleeting 1-frame hits or unverified background edge blobs as CRITICAL
            if not in_hook and len(grp) < 2 and max_occ < 0.25:
                continue
            if not has_verified_text and len(grp) < 2:
                continue
            caption_collision_count += 1
            sample_text = next((x[1] for x in grp if x[1] != "[VISUAL_TEXT]"), grp[0][1])
            sample_box = grp[0][2]
            if sample_box[3] > safe_box.y_max:
                zone_hint = f"{platform_label}'s bottom description bar"
            elif sample_box[2] > safe_box.x_max:
                zone_hint = f"{platform_label}'s right-side like & share buttons"
            else:
                zone_hint = f"{platform_label}'s top header"

            if not has_verified_text:
                sev = "WARN"
                title = f"Possible on-screen text is close to {zone_hint}"
                detail = (
                    f"High-contrast graphic/text sits near {zone_hint}. "
                    "Double-check the red overlay box so viewers can read it cleanly."
                )
            else:
                sev = "CRITICAL" if in_hook else "HIGH"
                title = f"Your subtitle is hidden behind {zone_hint}"
                detail = (
                    f'Viewers will struggle to read "{sample_text}" because {max_occ * 100:.0f}% of it '
                    f"is covered by {zone_hint}."
                )

            diagnostics.append(
                DiagnosticEvent(
                    code="SAFEZONE_CAPTION_OCCLUSION",
                    layer="layer1_hygiene",
                    severity=sev,
                    title=title,
                    detail=detail,
                    start_sec=round(g_start, 2),
                    end_sec=round(g_end, 2),
                    capcut_tc_in=seconds_to_capcut_tc(g_start, meta.fps),
                    capcut_tc_out=seconds_to_capcut_tc(g_end, meta.fps),
                    capcut_action_recipe=(
                        "In CapCut: Click your Caption Track -> Text -> Basic -> check 'Apply to all' -> "
                        "drag text UP into the middle safe area (keep it above the bottom quarter and clear of right-side icons)."
                    ),
                    metrics={
                        "sample_text": sample_text,
                        "bbox_norm": [round(v, 4) for v in sample_box],
                        "occluded_fraction": round(max_occ, 3),
                        "preset": preset,
                    },
                )
            )

    face_occluded_times = [
        ts for ts, fbbox in face_timeline if safe_box.occluded_fraction(fbbox) > FACE_OCCLUSION_THRESHOLD
    ]
    face_collision_count = 0
    face_occ_dur = len(face_occluded_times) / SAFEZONE_SAMPLE_FPS
    if face_occ_dur >= FACE_OCCLUSION_MIN_DURATION_SEC:
        face_collision_count = 1
        f_start = face_occluded_times[0]
        f_end = min(meta.duration_sec, face_occluded_times[-1] + 0.5)
        diagnostics.append(
            DiagnosticEvent(
                code="FACE_SAFEZONE_CLIP",
                layer="layer1_hygiene",
                severity="WARN",
                title=f"Your face gets covered by {platform_label}'s interface",
                detail=(
                    f"For {face_occ_dur:.1f}s, the speaker's face sits behind the app's buttons or top/bottom bars, "
                    "weakening eye contact."
                ),
                start_sec=round(f_start, 2),
                end_sec=round(f_end, 2),
                capcut_tc_in=seconds_to_capcut_tc(f_start, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(f_end, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Select your Video Track -> Video -> Basic -> adjust Position X/Y "
                    "so the speaker's eyes sit comfortably in the upper-center safe area."
                ),
                metrics={"occluded_duration_sec": round(face_occ_dur, 2)},
            )
        )

    return updated_ocr, caption_collision_count, face_collision_count, diagnostics


def inspect_safezone_and_capcut(
    video_path: Path,
    meta: InputMeta,
    wav_path: Path | None,
    preset: PlatformPreset = "universal_capcut",
) -> tuple[SafeZoneSummary, list[OCRFrameObservation], list[tuple[float, BoundingBoxNorm]], list[DiagnosticEvent]]:
    """Run 2fps YuNet face + WinRT OCR safe-zone, internal letterbox, CapCut end-slate & loop audit."""
    ocr_engine = OfflineOCREngine()

    face_detector = None
    if YUNET_MODEL_PATH.is_file():
        face_detector = cv2.FaceDetectorYN.create(
            str(YUNET_MODEL_PATH),
            "",
            (SAFEZONE_WORK_W, SAFEZONE_WORK_H),
            0.65,
            0.3,
            20,
        )

    raw_ocr_timeline: list[OCRFrameObservation] = []
    face_timeline: list[tuple[float, BoundingBoxNorm]] = []
    diagnostics: list[DiagnosticEvent] = []

    total_frames = 0
    face_frames = 0
    ocr_frames = 0
    non_tail_frames = 0
    letterbox_frames = 0

    watermark_hits: dict[str, list[float]] = {}
    capcut_endslate_detected = False
    endslate_first_sec: float | None = None
    max_body_luma = 0.0
    endslate_window_start = max(0.0, meta.duration_sec - 3.2)

    is_vertical_container = (
        meta.height > 0
        and abs((meta.width / float(meta.height)) - VERTICAL_ASPECT_TARGET) <= VERTICAL_ASPECT_TOLERANCE
    )

    prev_gray_ocr: np.ndarray | None = None
    prev_ocr_boxes: list[_OCRBox] | None = None
    prev_raw_boxes: list[_OCRBox] = []
    prev_face_bbox: BoundingBoxNorm | None = None

    try:
        for _, ts, bgr in stream_video_frames(
            video_path,
            width=SAFEZONE_WORK_W,
            height=SAFEZONE_WORK_H,
            fps=SAFEZONE_SAMPLE_FPS,
            pix_fmt="bgr24",
            preserve_aspect=True,
        ):
            total_frames += 1
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            mean_luma = float(np.mean(gray))
            in_endslate_tail = ts >= endslate_window_start and meta.duration_sec >= 4.0
            if not in_endslate_tail:
                non_tail_frames += 1
                max_body_luma = max(max_body_luma, mean_luma)
                if is_vertical_container and _has_internal_letterbox_bars(gray):
                    letterbox_frames += 1

            frame_diff = (
                float(np.mean(np.abs(gray.astype(np.int16) - prev_gray_ocr.astype(np.int16))))
                if prev_gray_ocr is not None
                else 999.0
            )
            is_near_identical = (
                prev_gray_ocr is not None
                and prev_ocr_boxes is not None
                and (not in_endslate_tail)
                and frame_diff < 2.2
            )
            # In mid-clip steady segments (no scene cut), probe OCR at 1fps to protect Celeron wall-time
            can_skip_steady_ocr = (
                prev_ocr_boxes is not None
                and ts > 3.5
                and (not in_endslate_tail)
                and frame_diff < 16.0
                and (total_frames % 2 == 0)
            )

            # 1. YuNet primary face detection (2fps in hook/tail/cuts, 1fps in steady mid-clip)
            if is_near_identical or can_skip_steady_ocr:
                if prev_face_bbox is not None:
                    face_frames += 1
                    face_timeline.append((round(ts, 2), prev_face_bbox))
            elif face_detector is not None:
                _, faces = face_detector.detect(bgr)
                if faces is not None and len(faces) > 0:
                    face_frames += 1
                    best = max(faces, key=lambda f: float(f[2] * f[3]))
                    fx, fy, fw, fh = float(best[0]), float(best[1]), float(best[2]), float(best[3])
                    fbbox: BoundingBoxNorm = (
                        round(max(0.0, fx / SAFEZONE_WORK_W), 4),
                        round(max(0.0, fy / SAFEZONE_WORK_H), 4),
                        round(min(1.0, (fx + fw) / SAFEZONE_WORK_W), 4),
                        round(min(1.0, (fy + fh) / SAFEZONE_WORK_H), 4),
                    )
                    prev_face_bbox = fbbox
                    face_timeline.append((round(ts, 2), fbbox))
                else:
                    prev_face_bbox = None

            # 2. OCR & visual text detection (reuse cached boxes on near-identical or steady mid-clip frames)
            if (is_near_identical or can_skip_steady_ocr) and prev_ocr_boxes is not None:
                boxes = prev_ocr_boxes
            else:
                raw_boxes = ocr_engine.recognize_frame(bgr)
                boxes = _filter_temporally_persistent_fallback_boxes(prev_raw_boxes, raw_boxes)
                prev_raw_boxes = raw_boxes
                prev_gray_ocr = gray
                prev_ocr_boxes = boxes

            frame_has_valid_ocr = False
            frame_is_endslate = False

            for bx in boxes:
                clean_words = _extract_unicode_words(bx.text)
                if bx.text != "[VISUAL_TEXT]" and not _is_meaningful_ocr_line(bx.text):
                    continue

                # Check CapCut End-Slate in final 3.2s
                if in_endslate_tail and bx.text != "[VISUAL_TEXT]":
                    if _matches_keyword(bx.text, ("capcut",)) is not None:
                        capcut_endslate_detected = True
                        frame_is_endslate = True
                        if endslate_first_sec is None:
                            endslate_first_sec = ts
                        continue

                # Check corner third-party watermarks
                if not in_endslate_tail and bx.text != "[VISUAL_TEXT]" and _is_corner_box(bx.bbox_norm):
                    kw = _matches_keyword(bx.text, WATERMARK_KEYWORDS)
                    if kw is not None:
                        watermark_hits.setdefault(kw, []).append(ts)
                        continue

                frame_has_valid_ocr = True
                raw_ocr_timeline.append(
                    OCRFrameObservation(
                        time_sec=round(ts, 2),
                        text=bx.text,
                        word_count=0 if bx.text == "[VISUAL_TEXT]" else len(clean_words),
                        bbox_norm=tuple(round(v, 4) for v in bx.bbox_norm),  # type: ignore[arg-type]
                        in_safe_zone=True,
                    )
                )

            # Visual dark-background + centered bright logo heuristic for CapCut default ending
            if in_endslate_tail and not frame_is_endslate and max_body_luma > 42.0:
                if mean_luma < ENDSLATE_DARK_LUMA_THRESHOLD:
                    h, w = gray.shape
                    center_crop = gray[int(h * 0.30) : int(h * 0.70), int(w * 0.15) : int(w * 0.85)]
                    border_top = gray[: int(h * 0.15), :]
                    border_bot = gray[int(h * 0.85) :, :]
                    border_luma = 0.5 * (float(np.mean(border_top)) + float(np.mean(border_bot)))
                    if border_luma < 18.0 and float(np.percentile(center_crop, 98)) > 165.0:
                        capcut_endslate_detected = True
                        if endslate_first_sec is None:
                            endslate_first_sec = ts

            if frame_has_valid_ocr:
                ocr_frames += 1
    finally:
        ocr_engine.close()

    # 3. Evaluate preset-specific safe-zone collisions (reusable for instant <15ms represet)
    ocr_timeline, caption_collision_count, face_collision_count, sz_diags = (
        evaluate_safezone_preset_diagnostics(meta, raw_ocr_timeline, face_timeline, preset)
    )
    diagnostics.extend(sz_diags)

    # 4. Internal Letterbox / Pillarboxing diagnostic (>70% of body frames have >12% black bars)
    internal_letterbox_detected = (
        is_vertical_container
        and non_tail_frames >= 3
        and (letterbox_frames / float(non_tail_frames)) >= 0.70
    )
    if internal_letterbox_detected:
        diagnostics.append(
            DiagnosticEvent(
                code="INTERNAL_LETTERBOX_BARS",
                layer="layer1_hygiene",
                severity="HIGH",
                title="Black bars around your video shrink the screen on phones",
                detail=(
                    "Wide black borders cover over 12% of your 9:16 frame (usually from pasting a horizontal clip). "
                    "Full-screen clips get higher engagement and avoid 'low-effort' reach drops."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in="00:00:00",
                capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Select your clip -> Video -> Basic -> increase Scale until the image fills "
                    "the full 9:16 screen with zero black bars."
                ),
                metrics={"letterbox_frame_ratio": round(letterbox_frames / float(max(1, non_tail_frames)), 3)},
            )
        )

    # 5. CapCut End-Slate diagnostic
    if capcut_endslate_detected:
        es_start = endslate_first_sec if endslate_first_sec is not None else max(0.0, meta.duration_sec - 2.0)
        diagnostics.append(
            DiagnosticEvent(
                code="CAPCUT_END_SLATE_DETECTED",
                layer="layer1_hygiene",
                severity="CRITICAL",
                title="You left the default CapCut ending logo on the clip",
                detail=(
                    "The black CapCut logo at the end breaks seamless replay loops and signals an unpolished upload to Reels and Shorts."
                ),
                start_sec=round(es_start, 2),
                end_sec=meta.duration_sec,
                capcut_tc_in=seconds_to_capcut_tc(es_start, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Click the black 'Ending' clip at the very end of your timeline and press Delete "
                    "(turn off 'Add default ending' under CapCut Settings -> Edit)."
                ),
                metrics={"endslate_start_sec": round(es_start, 2)},
            )
        )

    # 6. Corner watermark diagnostic
    watermark_detected = False
    for kw, hits in watermark_hits.items():
        if len(hits) >= 3:
            watermark_detected = True
            diagnostics.append(
                DiagnosticEvent(
                    code="WATERMARK_DETECTED",
                    layer="layer1_hygiene",
                    severity="CRITICAL",
                    title=f"A {kw.upper()} watermark is visible in the corner",
                    detail=(
                        f"Visible '{kw}' watermarks across the clip tell Instagram Reels and YouTube Shorts "
                        "it's a repost, which sharply limits reach."
                    ),
                    start_sec=round(hits[0], 2),
                    end_sec=round(hits[-1], 2),
                    capcut_tc_in=seconds_to_capcut_tc(hits[0], meta.fps),
                    capcut_tc_out=seconds_to_capcut_tc(hits[-1], meta.fps),
                    capcut_action_recipe=(
                        "Export a clean version directly from your CapCut project without another app's logo in the corner."
                    ),
                    metrics={"watermark": kw, "frame_hits": len(hits)},
                )
            )

    # 7. Head/Tail Loop Seam & Trailing Black/Freeze
    trailing_defect_sec, loop_score, has_trailing_defect = _inspect_head_tail_loop(
        video_path, meta, wav_path
    )
    if has_trailing_defect and not capcut_endslate_detected:
        t_start = max(0.0, meta.duration_sec - trailing_defect_sec)
        diagnostics.append(
            DiagnosticEvent(
                code="TRAILING_BLACK_OR_FREEZE",
                layer="layer1_hygiene",
                severity="HIGH",
                title="Dead black or frozen frames at the end break the replay loop",
                detail=(
                    f"There is {trailing_defect_sec:.2f}s of black or frozen stillness at the end, "
                    "causing viewers to swipe instead of rewatching."
                ),
                start_sec=round(t_start, 2),
                end_sec=meta.duration_sec,
                capcut_tc_in=seconds_to_capcut_tc(t_start, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Zoom into the end of your timeline, place playhead at "
                    f"{seconds_to_capcut_tc(t_start, meta.fps)}, press Ctrl+B (Split), and delete the dead tail."
                ),
                metrics={"trailing_defect_sec": trailing_defect_sec},
            )
        )

    denom = max(1, total_frames)
    summary = SafeZoneSummary(
        preset=preset,
        caption_collision_count=caption_collision_count,
        face_collision_count=face_collision_count,
        capcut_end_slate_detected=capcut_endslate_detected,
        watermark_detected=watermark_detected,
        internal_letterbox_detected=internal_letterbox_detected,
        trailing_defect_sec=trailing_defect_sec,
        loop_continuity_score=loop_score,
        face_presence_ratio=round(face_frames / denom, 3),
        ocr_coverage_ratio=round(ocr_frames / denom, 3),
    )
    return summary, ocr_timeline, face_timeline, diagnostics
