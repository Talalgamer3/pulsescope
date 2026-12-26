"""Layer 2: 10fps 180x320 sensory oscilloscope (shake vs motion, cuts, dead-air, sync)."""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
from scipy.io import wavfile

from pulsescope.config import (
    CUT_AUDIO_SYNC_TOLERANCE_SEC,
    CUT_HSV_COMBO,
    CUT_HSV_STRONG,
    CUT_LUMA_COMBO,
    CUT_REFRACTORY_SEC,
    INTRO_DEAD_AIR_SEC,
    MID_CLIP_DEAD_AIR_SEC,
    SENSORY_SAMPLE_FPS,
    SENSORY_WORK_H,
    SENSORY_WORK_W,
    SHAKE_MIN_JITTER_PX,
    SHAKE_ZCR_MIN_HZ,
    STATIC_DEAD_ZONE_SEC,
    WHIPLASH_MIN_CUTS,
    WHIPLASH_WINDOW_SEC,
)
from pulsescope.phase2.psychophysics import PsychophysicsStreamAccumulator
from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase1_models import (
    DeadAirSpan,
    InputMeta,
    Layer2Report,
    OCRFrameObservation,
    SensoryTimeseriesPoint,
    ShotCut,
)
from pulsescope.utils.ffmpeg_runner import stream_video_frames
from pulsescope.utils.timecode import seconds_to_capcut_tc

_LK_PARAMS = {
    "winSize": (15, 15),
    "maxLevel": 2,
    "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 15, 0.03),
}
_CORNER_PARAMS = {
    "maxCorners": 80,
    "qualityLevel": 0.02,
    "minDistance": 8,
    "blockSize": 5,
}


def _analyze_audio_envelopes(
    wav_path: Path | None,
    duration_sec: float,
    fps: float,
) -> tuple[
    list[float],
    list[float],
    list[float],
    list[DeadAirSpan],
    list[DiagnosticEvent],
]:
    """Compute 1s RMS/Spectral Flux curves, onset timestamps, and dead-air spans."""
    n_secs = max(1, int(math.ceil(duration_sec)))
    rms_1s = [-60.0] * n_secs
    flux_1s = [0.0] * n_secs
    onsets: list[float] = []
    dead_air_spans: list[DeadAirSpan] = []
    diagnostics: list[DiagnosticEvent] = []

    if wav_path is None or not wav_path.is_file():
        return rms_1s, flux_1s, onsets, dead_air_spans, diagnostics

    try:
        sr, data = wavfile.read(str(wav_path))
    except Exception:
        return rms_1s, flux_1s, onsets, dead_air_spans, diagnostics
    if data.size < sr // 10:
        return rms_1s, flux_1s, onsets, dead_air_spans, diagnostics

    samples = data.astype(np.float32) / 32768.0
    if samples.ndim > 1:
        samples = samples.mean(axis=1)

    hop = max(1, int(sr * 0.025))  # 25 ms bins
    n_fft = 512
    n_frames = max(1, (samples.size - n_fft) // hop + 1)
    hann = np.hanning(n_fft).astype(np.float32)

    rms_db = np.empty(n_frames, dtype=np.float32)
    flux = np.zeros(n_frames, dtype=np.float32)
    prev_mag: np.ndarray | None = None

    for k in range(n_frames):
        start = k * hop
        frame = samples[start : start + n_fft]
        if frame.size < n_fft:
            frame = np.pad(frame, (0, n_fft - frame.size))
        rms_val = float(np.sqrt(np.mean(frame * frame) + 1e-12))
        rms_db[k] = 20.0 * math.log10(rms_val)

        mag = np.abs(np.fft.rfft(frame * hann))
        if prev_mag is not None:
            diff = mag - prev_mag
            flux[k] = float(np.sum(diff[diff > 0.0]))
        prev_mag = mag

    # Normalize spectral flux to [0, 1+] scale
    flux_p95 = float(np.percentile(flux, 95)) if flux.size > 4 else 1.0
    norm_flux = flux / max(flux_p95, 1e-6)

    # Aggregate 25 ms bins into 1.0 s buckets
    bins_per_sec = max(1, int(round(1.0 / 0.025)))
    for sec in range(n_secs):
        lo = sec * bins_per_sec
        hi = min(n_frames, (sec + 1) * bins_per_sec)
        if lo < hi:
            rms_1s[sec] = round(float(np.mean(rms_db[lo:hi])), 2)
            flux_1s[sec] = round(float(np.mean(norm_flux[lo:hi])), 3)

    # Adaptive silence threshold
    active_bins = rms_db[rms_db > -42.0]
    if active_bins.size > 0:
        med_active = float(np.median(active_bins))
        silence_thresh = max(-42.0, min(-26.0, med_active - 18.0))
    else:
        silence_thresh = -42.0

    # Audio onset timestamps (flux peaks + silence-to-sound transitions)
    flux_thresh = float(np.mean(norm_flux) + 1.2 * np.std(norm_flux))
    for k in range(1, n_frames - 1):
        is_flux_peak = (
            norm_flux[k] > max(0.35, flux_thresh)
            and norm_flux[k] >= norm_flux[k - 1]
            and norm_flux[k] >= norm_flux[k + 1]
        )
        is_sound_onset = rms_db[k] >= silence_thresh and rms_db[k - 1] < silence_thresh
        if is_flux_peak or is_sound_onset:
            t_k = k * 0.025
            if not onsets or (t_k - onsets[-1]) >= 0.08:
                onsets.append(t_k)

    # Contiguous silence spans -> INTRO_DEAD_AIR and MID_CLIP_DEAD_AIR
    silent_mask = rms_db < silence_thresh
    idx = 0
    while idx < n_frames:
        if not silent_mask[idx]:
            idx += 1
            continue
        end_idx = idx
        while end_idx < n_frames and silent_mask[end_idx]:
            end_idx += 1

        span_start = idx * 0.025
        span_end = min(duration_sec, end_idx * 0.025)
        span_dur = span_end - span_start
        is_intro = idx == 0
        is_tail = span_end >= (duration_sec - 0.15)

        if is_intro and span_dur > INTRO_DEAD_AIR_SEC and span_dur < (duration_sec - 0.2):
            tc_in = seconds_to_capcut_tc(span_start, fps)
            tc_out = seconds_to_capcut_tc(span_end, fps)
            dead_air_spans.append(
                DeadAirSpan(
                    start_sec=round(span_start, 3),
                    end_sec=round(span_end, 3),
                    duration_sec=round(span_dur, 3),
                    capcut_tc_in=tc_in,
                    capcut_tc_out=tc_out,
                    is_intro=True,
                )
            )
            diagnostics.append(
                DiagnosticEvent(
                    code="INTRO_DEAD_AIR",
                    layer="layer2_sensory",
                    severity="CRITICAL",
                    title="Silent gap at the very start makes viewers swipe immediately",
                    detail=(
                        f"Your clip opens with {span_dur:.2f}s of silence before anything is heard. "
                        "Viewers decide whether to keep watching in the first split second."
                    ),
                    start_sec=round(span_start, 3),
                    end_sec=round(span_end, 3),
                    capcut_tc_in=tc_in,
                    capcut_tc_out=tc_out,
                    capcut_action_recipe=(
                        f"In CapCut: Zoom into 00:00:00, place playhead at {tc_out} right before "
                        "your first sound wave, and press 'Q' (Trim Left) so sound hits on frame 1."
                    ),
                    metrics={"dead_air_sec": round(span_dur, 3)},
                )
            )
        elif (not is_intro) and (not is_tail) and span_dur > MID_CLIP_DEAD_AIR_SEC:
            tc_in = seconds_to_capcut_tc(span_start, fps)
            tc_out = seconds_to_capcut_tc(span_end, fps)
            dead_air_spans.append(
                DeadAirSpan(
                    start_sec=round(span_start, 3),
                    end_sec=round(span_end, 3),
                    duration_sec=round(span_dur, 3),
                    capcut_tc_in=tc_in,
                    capcut_tc_out=tc_out,
                    is_intro=False,
                )
            )
            diagnostics.append(
                DiagnosticEvent(
                    code="MID_CLIP_DEAD_AIR",
                    layer="layer2_sensory",
                    severity="HIGH",
                    title="Awkward silent pause interrupts your momentum",
                    detail=(
                        f"There is a {span_dur:.2f}s drop into silence here ({tc_in} to {tc_out}). "
                        "Unfilled pauses give mobile viewers a reason to scroll."
                    ),
                    start_sec=round(span_start, 3),
                    end_sec=round(span_end, 3),
                    capcut_tc_in=tc_in,
                    capcut_tc_out=tc_out,
                    capcut_action_recipe=(
                        f"In CapCut: Split at {tc_in} (Ctrl+B) and {tc_out} (Ctrl+B), then delete the "
                        "silent breath (or run CapCut -> Audio -> Auto Cut)."
                    ),
                    metrics={"dead_air_sec": round(span_dur, 3)},
                )
            )
        idx = end_idx

    return rms_1s, flux_1s, onsets, dead_air_spans, diagnostics


def _compute_shake_and_zoom_per_sec(
    dx_list: list[float],
    dy_list: list[float],
    scale_list: list[float],
    sample_fps: float,
) -> tuple[float, float]:
    """Separate high-frequency sign-reversing camera shake from smooth zoom/pan."""
    n = len(dx_list)
    if n < 2:
        return 0.0, 0.0

    dx = np.asarray(dx_list, dtype=np.float32)
    dy = np.asarray(dy_list, dtype=np.float32)
    sc = np.asarray(scale_list, dtype=np.float32)
    trans_mag = np.hypot(dx, dy)

    # Count direction reversals on active translation steps
    reversals = 0
    for i in range(1, n):
        rev_x = (dx[i] * dx[i - 1] < 0.0) and (abs(dx[i]) > 0.5 or abs(dx[i - 1]) > 0.5)
        rev_y = (dy[i] * dy[i - 1] < 0.0) and (abs(dy[i]) > 0.5 or abs(dy[i - 1]) > 0.5)
        if rev_x or rev_y:
            reversals += 1

    dur = max(0.1, n / sample_fps)
    zcr_hz = reversals / dur
    med_trans = float(np.median(trans_mag))

    # High-frequency direction reversal with visible amplitude -> camera shake
    if zcr_hz >= SHAKE_ZCR_MIN_HZ and med_trans >= SHAKE_MIN_JITTER_PX:
        shake_score = med_trans * min(2.0, zcr_hz / SHAKE_ZCR_MIN_HZ)
    else:
        shake_score = 0.0

    # Smooth monotonic zoom or smooth steady pan -> controlled camera motion
    scale_deltas = sc - 1.0
    same_sign_zoom = (
        int(np.sum(scale_deltas > 0.0015)) >= max(3, n // 2)
        or int(np.sum(scale_deltas < -0.0015)) >= max(3, n // 2)
    )
    smooth_pan = (zcr_hz < 2.0) and (med_trans >= 0.8) and (shake_score == 0.0)
    zoom_mag = float(np.sum(np.abs(scale_deltas))) if same_sign_zoom else 0.0
    pan_bonus = 0.15 * med_trans if smooth_pan else 0.0
    controlled_motion = zoom_mag * 10.0 + pan_bonus
    return round(float(shake_score), 3), round(float(controlled_motion), 3)


def analyze_sensory_oscilloscope(
    video_path: Path,
    meta: InputMeta,
    wav_path: Path | None,
    ocr_timeline: list[OCRFrameObservation] | None = None,
) -> tuple[Layer2Report, list[DiagnosticEvent]]:
    """Run Layer 2 10fps 180x320 optical-flow, cut cadence, and audio sync analysis."""
    n_secs = max(1, int(math.ceil(meta.duration_sec)))
    rms_1s, flux_1s, audio_onsets, dead_air_spans, diagnostics = _analyze_audio_envelopes(
        wav_path, meta.duration_sec, meta.fps
    )

    sec_dx: list[list[float]] = [[] for _ in range(n_secs)]
    sec_dy: list[list[float]] = [[] for _ in range(n_secs)]
    sec_scale: list[list[float]] = [[] for _ in range(n_secs)]
    sec_subject: list[list[float]] = [[] for _ in range(n_secs)]
    sec_cuts = [0] * n_secs

    shot_cuts: list[ShotCut] = []
    last_cut_ts = -10.0

    prev_gray: np.ndarray | None = None
    prev_hist: np.ndarray | None = None
    prev_pts: np.ndarray | None = None
    psy_acc = PsychophysicsStreamAccumulator(SENSORY_SAMPLE_FPS)

    for _, ts, bgr in stream_video_frames(
        video_path,
        width=SENSORY_WORK_W,
        height=SENSORY_WORK_H,
        fps=SENSORY_SAMPLE_FPS,
        pix_fmt="bgr24",
    ):
        sec_idx = min(n_secs - 1, int(ts))
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)

        is_cut = False
        subj_frame_val = 0.0
        if prev_gray is not None and prev_hist is not None:
            hsv_dist = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA))
            luma_diff = float(np.mean(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32))))
            if (hsv_dist > CUT_HSV_STRONG or (hsv_dist > CUT_HSV_COMBO and luma_diff > CUT_LUMA_COMBO)) and (
                ts - last_cut_ts >= CUT_REFRACTORY_SEC
            ):
                is_cut = True
                last_cut_ts = ts
                sec_cuts[sec_idx] += 1
                audio_synced = any(
                    abs(ts - onset_t) <= CUT_AUDIO_SYNC_TOLERANCE_SEC for onset_t in audio_onsets
                )
                shot_cuts.append(
                    ShotCut(
                        time_sec=round(ts, 2),
                        capcut_tc=seconds_to_capcut_tc(ts, meta.fps),
                        strength=round(min(1.0, hsv_dist), 3),
                        audio_synced=audio_synced,
                    )
                )

            # Skip optical flow across hard shot cut boundaries so cuts never register as shake
            if not is_cut:
                if prev_pts is None or len(prev_pts) < 15:
                    prev_pts = cv2.goodFeaturesToTrack(prev_gray, mask=None, **_CORNER_PARAMS)

                dx_val, dy_val, scale_val, subj_val = 0.0, 0.0, 1.0, 0.0
                if prev_pts is not None and len(prev_pts) >= 6:
                    next_pts, status_fwd, _ = cv2.calcOpticalFlowPyrLK(
                        prev_gray, gray, prev_pts, None, **_LK_PARAMS
                    )
                    if next_pts is not None and status_fwd is not None:
                        # Forward-backward LK consistency eliminates border/aperture tracking glitches
                        back_pts, status_bwd, _ = cv2.calcOpticalFlowPyrLK(
                            gray, prev_gray, next_pts, None, **_LK_PARAMS
                        )
                        if back_pts is not None and status_bwd is not None:
                            fb_err = np.linalg.norm(
                                prev_pts.reshape(-1, 2) - back_pts.reshape(-1, 2), axis=1
                            )
                            good_mask = (
                                (status_fwd.ravel() == 1)
                                & (status_bwd.ravel() == 1)
                                & (fb_err < 1.5)
                            )
                        else:
                            good_mask = status_fwd.ravel() == 1

                        p0 = prev_pts[good_mask].reshape(-1, 2)
                        p1 = next_pts[good_mask].reshape(-1, 2)
                        if len(p0) >= 6:
                            mat, inliers = cv2.estimateAffinePartial2D(
                                p0,
                                p1,
                                method=cv2.RANSAC,
                                ransacReprojThreshold=2.0,
                                maxIters=200,
                            )
                            if mat is not None:
                                dx_val = float(mat[0, 2])
                                dy_val = float(mat[1, 2])
                                scale_val = float(math.hypot(mat[0, 0], mat[1, 0]))
                                pred = (p0 @ mat[:, :2].T) + mat[:, 2]
                                residuals = np.linalg.norm(p1 - pred, axis=1)
                                if inliers is not None:
                                    out_mask = inliers.ravel() == 0
                                    out_ratio = float(np.count_nonzero(out_mask)) / float(len(p0))
                                    # Require >=15% independent outlier points to claim foreground motion;
                                    # otherwise the frame is moving rigidly under global camera transform.
                                    if out_ratio >= 0.15 and np.count_nonzero(out_mask) >= 4:
                                        subj_val = float(np.median(residuals[out_mask])) * min(
                                            1.0, out_ratio / 0.30
                                        )
                                    else:
                                        subj_val = float(np.median(residuals))
                                else:
                                    subj_val = float(np.median(residuals))
                            else:
                                disp = p1 - p0
                                dx_val = float(np.median(disp[:, 0]))
                                dy_val = float(np.median(disp[:, 1]))
                                res = np.linalg.norm(disp - np.array([dx_val, dy_val]), axis=1)
                                subj_val = float(np.median(res))
                        prev_pts = p1.reshape(-1, 1, 2) if len(p1) >= 20 else None

                sec_dx[sec_idx].append(dx_val)
                sec_dy[sec_idx].append(dy_val)
                sec_scale[sec_idx].append(scale_val)
                sec_subject[sec_idx].append(subj_val)
                subj_frame_val = subj_val
            else:
                prev_pts = None

        psy_acc.update(ts, hsv, gray, is_cut=is_cut, subject_motion=subj_frame_val)
        prev_gray = gray
        prev_hist = hist

    # Build 1-second timeseries
    timeseries: list[SensoryTimeseriesPoint] = []
    shake_secs: list[int] = []

    for sec in range(n_secs):
        shake_val, ctrl_zoom = _compute_shake_and_zoom_per_sec(
            sec_dx[sec], sec_dy[sec], sec_scale[sec], SENSORY_SAMPLE_FPS
        )
        subj_mean = float(np.mean(sec_subject[sec])) if sec_subject[sec] else 0.0
        # Ensure global shake cannot masquerade as productive foreground motion
        if shake_val >= 1.5 and subj_mean < 1.2:
            subj_mean = min(subj_mean, 0.5)
        if shake_val >= 1.8:
            shake_secs.append(sec)

        timeseries.append(
            SensoryTimeseriesPoint(
                sec=sec,
                subject_motion=round(subj_mean, 3),
                camera_shake=round(shake_val, 3),
                controlled_zoom=round(ctrl_zoom, 3),
                cut_count=sec_cuts[sec],
                rms_dbfs=rms_1s[sec],
                spectral_flux=flux_1s[sec],
            )
        )

    mean_subj = round(float(np.mean([p.subject_motion for p in timeseries])), 3)
    mean_shake = round(float(np.mean([p.camera_shake for p in timeseries])), 3)
    cuts_per_min = round((len(shot_cuts) / max(meta.duration_sec, 1.0)) * 60.0, 2)
    cut_sync_score = (
        round((sum(1 for c in shot_cuts if c.audio_synced) / len(shot_cuts)) * 100.0, 1)
        if shot_cuts
        else 100.0
    )

    # Diagnostic: Excessive Camera Shake (sustained >= 2s or high global average)
    if len(shake_secs) >= 2 or mean_shake >= 1.5:
        s_start = float(shake_secs[0]) if shake_secs else 0.0
        s_end = min(meta.duration_sec, float(shake_secs[-1] + 1) if shake_secs else meta.duration_sec)
        diagnostics.append(
            DiagnosticEvent(
                code="EXCESSIVE_CAMERA_SHAKE",
                layer="layer2_sensory",
                severity="HIGH",
                title="Shaky handheld camera makes this shot tiring to watch",
                detail=(
                    f"Rapid camera jitter across {len(shake_secs)}s tires viewers' eyes on phone screens "
                    "and makes the clip feel amateur."
                ),
                start_sec=round(s_start, 2),
                end_sec=round(s_end, 2),
                capcut_tc_in=seconds_to_capcut_tc(s_start, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(s_end, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Select the shaky clip -> Video -> Basic -> turn ON 'Stabilize' "
                    "and choose 'Recommended' (or 'Most stable')."
                ),
                metrics={
                    "mean_camera_shake": mean_shake,
                    "mean_subject_motion": mean_subj,
                    "shaky_seconds": len(shake_secs),
                },
            )
        )

    # Diagnostic: Static Visual Dead Zones (>4.5s without cut, zoom, subject motion, or new caption)
    ocr_change_times: set[int] = set()
    if ocr_timeline:
        prev_txt = ""
        for obs in ocr_timeline:
            if obs.text != prev_txt:
                ocr_change_times.add(int(obs.time_sec))
                prev_txt = obs.text

    subj_vals = [p.subject_motion for p in timeseries]
    subj_p25 = float(np.percentile(subj_vals, 25)) if subj_vals else 0.2
    subj_static_ceil = max(0.35, min(1.0, subj_p25 + 0.15))

    cut_boundaries = [0.0] + [c.time_sec for c in shot_cuts] + [meta.duration_sec]
    for i in range(len(cut_boundaries) - 1):
        seg_start = cut_boundaries[i]
        seg_end = cut_boundaries[i + 1]
        if (seg_end - seg_start) <= STATIC_DEAD_ZONE_SEC:
            continue
        sec_lo = int(seg_start)
        sec_hi = min(n_secs, int(math.ceil(seg_end)))
        seg_pts = timeseries[sec_lo:sec_hi]
        if not seg_pts:
            continue
        has_zoom = any(p.controlled_zoom > 0.15 for p in seg_pts)
        has_subject = float(np.mean([p.subject_motion for p in seg_pts])) > subj_static_ceil
        has_ocr_change = any(s in ocr_change_times for s in range(sec_lo + 1, sec_hi))
        if not has_zoom and not has_subject and not has_ocr_change:
            diagnostics.append(
                DiagnosticEvent(
                    code="STATIC_VISUAL_DEAD_ZONE",
                    layer="layer2_sensory",
                    severity="MEDIUM",
                    title="Nothing changes visually for too long here",
                    detail=(
                        f"For {seg_end - seg_start:.1f}s there is no movement, cut, zoom, or new text on screen, "
                        "which makes eyes drift off."
                    ),
                    start_sec=round(seg_start, 2),
                    end_sec=round(seg_end, 2),
                    capcut_tc_in=seconds_to_capcut_tc(seg_start, meta.fps),
                    capcut_tc_out=seconds_to_capcut_tc(seg_end, meta.fps),
                    capcut_action_recipe=(
                        f"In CapCut: Between {seconds_to_capcut_tc(seg_start, meta.fps)} and "
                        f"{seconds_to_capcut_tc(seg_end, meta.fps)}, add a gentle slow zoom "
                        "(Scale 100% -> 108%), a B-roll cutaway, or pop a short keyword on screen."
                    ),
                    metrics={"span_sec": round(seg_end - seg_start, 2)},
                )
            )

    # Diagnostic: Over-Edit Whiplash (>=5 hard cuts in any rolling 3.5s window)
    if len(shot_cuts) >= WHIPLASH_MIN_CUTS:
        whiplash_flagged_until = -1.0
        for i in range(len(shot_cuts) - WHIPLASH_MIN_CUTS + 1):
            w_start = shot_cuts[i].time_sec
            w_end = shot_cuts[i + WHIPLASH_MIN_CUTS - 1].time_sec
            if w_start < whiplash_flagged_until:
                continue
            if (w_end - w_start) <= WHIPLASH_WINDOW_SEC:
                whiplash_flagged_until = w_end + 1.0
                diagnostics.append(
                    DiagnosticEvent(
                        code="OVER_EDIT_WHIPLASH",
                        layer="layer2_sensory",
                        severity="WARN",
                        title="Cuts happen too fast here — viewers can't follow what's on screen",
                        detail=(
                            f"{WHIPLASH_MIN_CUTS} rapid jump cuts in {w_end - w_start:.1f}s feel chaotic "
                            "unless they are intentionally hitting a fast music drop."
                        ),
                        start_sec=round(w_start, 2),
                        end_sec=round(w_end, 2),
                        capcut_tc_in=seconds_to_capcut_tc(w_start, meta.fps),
                        capcut_tc_out=seconds_to_capcut_tc(w_end, meta.fps),
                        capcut_action_recipe=(
                            "In CapCut: Give key visual shots at least 1 to 1.5 seconds to register before cutting."
                        ),
                        metrics={"cuts_in_window": WHIPLASH_MIN_CUTS, "window_sec": round(w_end - w_start, 2)},
                    )
                )

    report = Layer2Report(
        cuts_per_minute=cuts_per_min,
        shot_cuts=shot_cuts,
        dead_air_spans=dead_air_spans,
        cut_audio_sync_score=cut_sync_score,
        mean_subject_motion=mean_subj,
        mean_camera_shake=mean_shake,
        timeseries_1s=timeseries,
        raw_10fps_psychophysics=psy_acc.to_dict(),
    )
    return report, diagnostics
