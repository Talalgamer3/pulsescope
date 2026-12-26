"""Layer 4: Psychophysical & Algorithmic Survival Engine (100% Offline NumPy/SciPy/CV2).

Implements 5 deterministic pillars within <= 25 MB incremental RAM:
  1. Spectral Residual Saliency (Hou & Zhang 2007), Gaze-Lock Shannon Entropy H_gaze(t),
     Saliency Centroid trajectory (cx, cy), and Saccadic Cut Jumps (>35% frame height).
  2. Bayesian Visual Surprise D_KL(P_t || Q_t) over an EMA color-edge prior (tau = 2.5s)
     to detect Neural Habituation / Boredom Decay (>3.5s flat surprise).
  3. Lagged Audio-Visual Coherence / Mutual Correlation rho_AV (+-150ms binding window)
     separating embodied storytelling from decoupled 'wallpaper B-roll'.
  4. Discrete-Time Weibull Survival Model S(t), Steepest Drop-Off Cliff t*, S(3) Thumbstop
     Hold %, and Predicted Average Percentage Viewed (predicted_apv_pct).
  5. Algorithmic 200-View Ghosting & Tier-1 Graduation Gate evaluating compression/micro-entropy
     originality and duration-adjusted APV_required(T) = 52 + 48 * exp(-T / 22).
"""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
from scipy.io import wavfile

from pulsescope.config import SENSORY_SAMPLE_FPS, SENSORY_WORK_H, SENSORY_WORK_W
from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase1_models import Phase1Bundle
from pulsescope.schemas.phase2_models import (
    AlgorithmicVerdict,
    ContentArchetype,
    Layer3Report,
    PsychophysicsReport,
    SaccadicCutJump,
    SurvivalCurvePoint,
)
from pulsescope.utils.ffmpeg_runner import stream_video_frames
from pulsescope.utils.timecode import seconds_to_capcut_tc

SAL_W = 64
SAL_H = 114
_LOG_PIXELS = math.log(float(SAL_W * SAL_H))
_X_GRID, _Y_GRID = np.meshgrid(
    np.linspace(0.0, 1.0, SAL_W, dtype=np.float32),
    np.linspace(0.0, 1.0, SAL_H, dtype=np.float32),
)

EMA_TAU_SEC = 2.5
SACCADIC_JUMP_HEIGHT_THRESHOLD = 0.35
HABITUATION_DKL_FLOOR = 0.020
HABITUATION_MIN_STREAK_SEC = 4  # > 3.5s continuous decay


def compute_spectral_residual_saliency(
    gray_frame: np.ndarray,
) -> tuple[float, float, float]:
    """Compute 2D FFT log-spectrum residual saliency entropy and normalized centroid.

    Returns `(h_gaze_norm, cx_norm, cy_norm)`.
    """
    small = cv2.resize(gray_frame, (SAL_W, SAL_H), interpolation=cv2.INTER_AREA).astype(np.float32)
    if float(np.std(small)) < 1.0:
        return 1.0, 0.5, 0.5

    fft = np.fft.fft2(small)
    log_amp = np.log(np.abs(fft) + 1e-7)
    phase = np.angle(fft)
    avg_log_amp = cv2.blur(log_amp, (3, 3))
    residual = log_amp - avg_log_amp

    saliency = np.abs(np.fft.ifft2(np.exp(residual + 1j * phase))) ** 2
    saliency = cv2.GaussianBlur(saliency.astype(np.float32), (5, 5), 1.5)

    # Zero 2px border ring to avoid FFT wrap-around edge bias
    saliency[:2, :] = 0.0
    saliency[-2:, :] = 0.0
    saliency[:, :2] = 0.0
    saliency[:, -2:] = 0.0

    # Emphasize true focal proto-objects above diffuse background
    sal_sharp = saliency ** 1.6
    total = float(np.sum(sal_sharp))
    if total <= 1e-12:
        return 1.0, 0.5, 0.5

    prob = sal_sharp / total
    entropy = -float(np.sum(prob * np.log(prob + 1e-12)))
    h_norm = max(0.0, min(1.0, entropy / _LOG_PIXELS))

    cx = float(np.sum(prob * _X_GRID))
    cy = float(np.sum(prob * _Y_GRID))
    return round(h_norm, 4), round(max(0.0, min(1.0, cx)), 4), round(max(0.0, min(1.0, cy)), 4)


def compute_color_edge_distribution(
    hsv_frame: np.ndarray,
    gray_frame: np.ndarray,
) -> np.ndarray:
    """Build a smooth 32-bin normalized color + Sobel edge feature distribution P_t."""
    # 16 color bins: 8 Hue bins x 2 Saturation tiers
    h_bin = np.clip((hsv_frame[:, :, 0].astype(np.int32) * 8) // 180, 0, 7)
    s_tier = (hsv_frame[:, :, 1] >= 80).astype(np.int32)
    color_idx = h_bin * 2 + s_tier
    color_hist = np.bincount(color_idx.ravel(), minlength=16).astype(np.float32)

    # 16 Sobel edge orientation/strength bins on downsampled 64x114 gray
    small = cv2.resize(gray_frame, (SAL_W, SAL_H), interpolation=cv2.INTER_AREA).astype(np.float32)
    gx = cv2.Sobel(small, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(small, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    ang = (np.arctan2(gy, gx) + np.pi) / (2.0 * np.pi)  # [0, 1]
    ang_bin = np.clip((ang * 8.0).astype(np.int32), 0, 7)
    mag_med = max(8.0, float(np.percentile(mag, 65)))
    mag_tier = (mag >= mag_med).astype(np.int32)
    edge_idx = ang_bin * 2 + mag_tier
    edge_hist = np.bincount(edge_idx.ravel(), minlength=16).astype(np.float32)

    color_norm = color_hist / max(1.0, float(np.sum(color_hist)))
    edge_norm = edge_hist / max(1.0, float(np.sum(edge_hist)))
    joint = np.concatenate([0.55 * color_norm, 0.45 * edge_norm]) + 1e-4
    return joint / float(np.sum(joint))


class PsychophysicsStreamAccumulator:
    """Zero-copy per-frame accumulator fed during Layer 2's 10fps 180x320 stream."""

    def __init__(self, sample_fps: float = SENSORY_SAMPLE_FPS) -> None:
        self.sample_fps = max(1.0, float(sample_fps))
        self.alpha = 1.0 - math.exp(-(1.0 / self.sample_fps) / EMA_TAU_SEC)
        self._prior_q: np.ndarray | None = None
        self._prev_small_luma: np.ndarray | None = None

        self.ts_10fps: list[float] = []
        self.h_gaze_10fps: list[float] = []
        self.cx_10fps: list[float] = []
        self.cy_10fps: list[float] = []
        self.d_kl_10fps: list[float] = []
        self.is_cut_10fps: list[bool] = []
        self.subj_10fps: list[float] = []
        self.micro_diff_10fps: list[float] = []

    def update(
        self,
        ts: float,
        hsv_frame: np.ndarray,
        gray_frame: np.ndarray,
        is_cut: bool,
        subject_motion: float,
    ) -> None:
        h_gaze, cx, cy = compute_spectral_residual_saliency(gray_frame)
        p_t = compute_color_edge_distribution(hsv_frame, gray_frame)

        if self._prior_q is None:
            d_kl = 0.08  # Initial onset novelty at frame 0
            self._prior_q = p_t.copy()
        else:
            q = np.maximum(self._prior_q, 1e-6)
            d_kl = float(np.sum(p_t * np.log(p_t / q)))
            d_kl = max(0.0, d_kl)
            self._prior_q = (1.0 - self.alpha) * self._prior_q + self.alpha * p_t
            self._prior_q /= float(np.sum(self._prior_q))

        small_luma = cv2.resize(gray_frame, (32, 56), interpolation=cv2.INTER_AREA).astype(np.float32)
        if self._prev_small_luma is not None:
            mdiff = float(np.mean(np.abs(small_luma - self._prev_small_luma)))
        else:
            mdiff = 0.0
        self._prev_small_luma = small_luma

        self.ts_10fps.append(round(ts, 3))
        self.h_gaze_10fps.append(h_gaze)
        self.cx_10fps.append(cx)
        self.cy_10fps.append(cy)
        self.d_kl_10fps.append(round(d_kl, 5))
        self.is_cut_10fps.append(1.0 if is_cut else 0.0)  # type: ignore[arg-type]
        self.subj_10fps.append(round(float(subject_motion), 4))
        self.micro_diff_10fps.append(round(mdiff, 4))

    def to_dict(self) -> dict[str, list[float]]:
        return {
            "ts": self.ts_10fps,
            "h_gaze": self.h_gaze_10fps,
            "cx": self.cx_10fps,
            "cy": self.cy_10fps,
            "d_kl": self.d_kl_10fps,
            "is_cut": [float(v) for v in self.is_cut_10fps],
            "subj": self.subj_10fps,
            "micro_diff": self.micro_diff_10fps,
        }


def _extract_standalone_10fps_trace(
    video_path: Path,
    cut_times: set[float],
) -> dict[str, list[float]]:
    """Fallback 10fps stream extractor when Layer 4 is invoked standalone in unit tests."""
    acc = PsychophysicsStreamAccumulator(SENSORY_SAMPLE_FPS)
    for _, ts, bgr in stream_video_frames(
        video_path,
        width=SENSORY_WORK_W,
        height=SENSORY_WORK_H,
        fps=SENSORY_SAMPLE_FPS,
        pix_fmt="bgr24",
    ):
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        is_cut = any(abs(ts - ct) <= 0.06 for ct in cut_times)
        acc.update(ts, hsv, gray, is_cut=is_cut, subject_motion=0.0)
    return acc.to_dict()


def _compute_audio_10fps_energy(wav_path: Path | None, target_len: int) -> np.ndarray:
    """Compute 10fps (100ms bin) acoustic onset + dynamic energy envelope A(t)."""
    if target_len <= 0 or wav_path is None or not wav_path.is_file():
        return np.zeros(max(1, target_len), dtype=np.float32)

    try:
        sr, data = wavfile.read(str(wav_path))
    except Exception:
        return np.zeros(target_len, dtype=np.float32)
    if data.size < sr // 10:
        return np.zeros(target_len, dtype=np.float32)

    samples = data.astype(np.float32) / 32768.0
    if samples.ndim > 1:
        samples = samples.mean(axis=1)

    win = max(1, int(round(sr * 0.10)))  # 100ms bins matching 10fps video
    out = np.zeros(target_len, dtype=np.float32)
    prev_spec: np.ndarray | None = None
    hann = np.hanning(min(win, 1024)).astype(np.float32)
    n_fft = hann.size

    for k in range(target_len):
        s0 = k * win
        seg = samples[s0 : s0 + win]
        if seg.size == 0:
            break
        rms = float(np.sqrt(np.mean(seg * seg) + 1e-12))
        chunk = seg[:n_fft] if seg.size >= n_fft else np.pad(seg, (0, n_fft - seg.size))
        spec = np.abs(np.fft.rfft(chunk * hann))
        flux = float(np.sum(np.maximum(0.0, spec - prev_spec))) if prev_spec is not None else 0.0
        prev_spec = spec
        out[k] = rms * 2.5 + flux * 0.02

    return out


def compute_lagged_av_coherence(
    visual_vel_10fps: np.ndarray,
    audio_env_10fps: np.ndarray,
) -> tuple[float, int, float]:
    """Compute lagged cross-correlation rho_AV across +-150ms (lags -2..+2 at 10fps).

    Returns `(best_rho, best_lag_ms, av_coherence_score_0_100)`.
    """
    n = min(visual_vel_10fps.size, audio_env_10fps.size)
    if n < 8:
        return 0.0, 0, 50.0

    v = visual_vel_10fps[:n].astype(np.float64)
    a = audio_env_10fps[:n].astype(np.float64)

    v_std = float(np.std(v))
    a_std = float(np.std(a))
    if v_std < 1e-6 or a_std < 1e-6:
        return 0.0, 0, 50.0

    v_norm = (v - float(np.mean(v))) / v_std
    a_norm = (a - float(np.mean(a))) / a_std

    # Evaluate lags -2, -1, 0, +1, +2 (100ms steps; clamp lag +-2 weight slightly to center +-150ms)
    best_rho = -1.0
    best_lag_steps = 0
    for lag in (-2, -1, 0, 1, 2):
        if lag < 0:
            vv = v_norm[-lag:]
            aa = a_norm[: n + lag]
        elif lag > 0:
            vv = v_norm[: n - lag]
            aa = a_norm[lag:]
        else:
            vv = v_norm
            aa = a_norm
        if vv.size < 5:
            continue
        r = float(np.mean(vv * aa))
        # Soft windowing for +-150ms physiological binding envelope
        if abs(lag) == 2:
            r *= 0.92
        if r > best_rho:
            best_rho = r
            best_lag_steps = lag

    best_rho = max(-1.0, min(1.0, best_rho))
    lag_ms = int(best_lag_steps * 100)
    # Map [-0.15 .. +0.50+] -> [0 .. 100]
    coherence_score = max(0.0, min(100.0, ((best_rho + 0.15) / 0.65) * 100.0))
    return round(best_rho, 3), lag_ms, round(coherence_score, 1)


def required_apv_for_duration(duration_sec: float) -> float:
    """Duration-adjusted Tier-1 graduation curve: APV_req(T) = 52 + 48 * exp(-T / 22)."""
    t = max(3.0, float(duration_sec))
    return round(52.0 + 48.0 * math.exp(-t / 22.0), 1)


def analyze_psychophysics(
    phase1: Phase1Bundle,
    layer3: Layer3Report,
    archetype: ContentArchetype,
    existing_diagnostics: list[DiagnosticEvent],
    wav_path: Path | None = None,
    video_path: Path | None = None,
) -> tuple[PsychophysicsReport, list[DiagnosticEvent]]:
    """Execute full Layer 4 Psychophysics & Weibull Algorithmic Survival simulation."""
    meta = phase1.input_meta
    l2 = phase1.layer2_sensory
    n_secs = max(1, int(math.ceil(meta.duration_sec)))
    diagnostics: list[DiagnosticEvent] = []

    trace = l2.raw_10fps_psychophysics
    if not trace or not trace.get("h_gaze"):
        if video_path is not None and video_path.is_file():
            cut_set = {c.time_sec for c in l2.shot_cuts}
            trace = _extract_standalone_10fps_trace(video_path, cut_set)
        else:
            # Deterministic synthetic trace fallback when invoked with mock bundles
            trace = {
                "ts": [round(k * 0.1, 2) for k in range(n_secs * 10)],
                "h_gaze": [0.72] * (n_secs * 10),
                "cx": [0.5] * (n_secs * 10),
                "cy": [0.45] * (n_secs * 10),
                "d_kl": [0.05] * (n_secs * 10),
                "is_cut": [0.0] * (n_secs * 10),
                "subj": [0.5] * (n_secs * 10),
                "micro_diff": [2.0] * (n_secs * 10),
            }

    ts_arr = np.asarray(trace["ts"], dtype=np.float32)
    h_arr = np.asarray(trace["h_gaze"], dtype=np.float32)
    cx_arr = np.asarray(trace["cx"], dtype=np.float32)
    cy_arr = np.asarray(trace["cy"], dtype=np.float32)
    dkl_arr = np.asarray(trace["d_kl"], dtype=np.float32)
    cut_arr = np.asarray(trace["is_cut"], dtype=np.float32)
    subj_arr = np.asarray(trace["subj"], dtype=np.float32)
    mdiff_arr = np.asarray(trace["micro_diff"], dtype=np.float32)

    n_frames = h_arr.size

    # ------------------------------------------------------------------
    # 1. Saliency Entropy, Gaze-Lock Score & Saccadic Cut Jumps (>35% height)
    # ------------------------------------------------------------------
    mean_h_gaze = round(float(np.mean(h_arr)), 4) if n_frames else 0.75
    # Focused visual compositions sit ~0.58-0.78; scattered multi-element clutter >0.86
    gaze_lock_score = round(max(0.0, min(100.0, ((0.94 - mean_h_gaze) / 0.34) * 100.0)), 1)

    saccadic_jumps: list[SaccadicCutJump] = []
    saccadic_secs: set[int] = set()
    for k in range(1, n_frames):
        if cut_arr[k] > 0.5:
            # Screen physical displacement normalized to frame height = 1.0 (width = 9/16 = 0.5625)
            dx_h = (float(cx_arr[k]) - float(cx_arr[k - 1])) * (9.0 / 16.0)
            dy_h = float(cy_arr[k]) - float(cy_arr[k - 1])
            jump_frac = math.hypot(dx_h, dy_h)
            if jump_frac > SACCADIC_JUMP_HEIGHT_THRESHOLD:
                t_cut = float(ts_arr[k])
                saccadic_secs.add(min(n_secs - 1, int(t_cut)))
                saccadic_jumps.append(
                    SaccadicCutJump(
                        time_sec=round(t_cut, 2),
                        capcut_tc=seconds_to_capcut_tc(t_cut, meta.fps),
                        jump_height_pct=round(jump_frac * 100.0, 1),
                        from_centroid=(round(float(cx_arr[k - 1]), 3), round(float(cy_arr[k - 1]), 3)),
                        to_centroid=(round(float(cx_arr[k]), 3), round(float(cy_arr[k]), 3)),
                    )
                )

    if saccadic_jumps:
        worst = max(saccadic_jumps, key=lambda j: j.jump_height_pct)
        diagnostics.append(
            DiagnosticEvent(
                code="SACCADIC_GAZE_JUMP",
                layer="layer4_psychophysics",
                severity="WARN",
                title="Viewers' eyes have to jump across the screen on this cut",
                detail=(
                    f"At {worst.capcut_tc}, the main focal point suddenly shifts far across the frame, "
                    "creating a jarring visual snap."
                ),
                start_sec=worst.time_sec,
                end_sec=round(min(meta.duration_sec, worst.time_sec + 0.8), 2),
                capcut_tc_in=worst.capcut_tc,
                capcut_tc_out=seconds_to_capcut_tc(min(meta.duration_sec, worst.time_sec + 0.8), meta.fps),
                capcut_action_recipe=(
                    f"In CapCut at {worst.capcut_tc}: Nudge the incoming clip's Position Y "
                    "so the main subject lands near where viewers were already looking."
                ),
                metrics={"jump_count": len(saccadic_jumps), "max_jump_pct": worst.jump_height_pct},
            )
        )

    if mean_h_gaze > 0.88:
        diagnostics.append(
            DiagnosticEvent(
                code="HIGH_GAZE_SCATTER_ENTROPY",
                layer="layer4_psychophysics",
                severity="WARN",
                title="Frame looks cluttered — hard to tell where to look first",
                detail=(
                    "Too many competing details pull the eye in different directions on a small phone screen."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in="00:00:00",
                capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Zoom slightly into your main subject or add a light background vignette "
                    "so one clear focal point grabs the eye immediately."
                ),
                metrics={"mean_gaze_entropy": mean_h_gaze, "gaze_lock_score": gaze_lock_score},
            )
        )

    # ------------------------------------------------------------------
    # 2. Aggregate 1s Saliency & Bayesian Visual Surprise (KL-Divergence)
    # ------------------------------------------------------------------
    sec_dkl = np.zeros(n_secs, dtype=np.float32)
    sec_hgaze = np.full(n_secs, mean_h_gaze, dtype=np.float32)
    sec_cx = np.full(n_secs, 0.5, dtype=np.float32)
    sec_cy = np.full(n_secs, 0.5, dtype=np.float32)
    sec_subj = np.zeros(n_secs, dtype=np.float32)
    sec_mdiff = np.zeros(n_secs, dtype=np.float32)
    has_trace_subj = bool(n_frames and float(np.max(subj_arr)) > 1e-6)

    for sec in range(n_secs):
        mask = (ts_arr >= sec) & (ts_arr < (sec + 1.0))
        if np.any(mask):
            sec_dkl[sec] = float(np.percentile(dkl_arr[mask], 90))
            sec_hgaze[sec] = float(np.mean(h_arr[mask]))
            sec_cx[sec] = float(np.mean(cx_arr[mask]))
            sec_cy[sec] = float(np.mean(cy_arr[mask]))
            sec_mdiff[sec] = float(np.mean(mdiff_arr[mask]))
            if has_trace_subj:
                sec_subj[sec] = float(np.mean(subj_arr[mask]))
            elif sec < len(l2.timeseries_1s):
                sec_subj[sec] = float(l2.timeseries_1s[sec].subject_motion)
        elif sec < len(l2.timeseries_1s):
            sec_subj[sec] = float(l2.timeseries_1s[sec].subject_motion)

    mean_dkl = round(float(np.mean(sec_dkl)), 4)

    # Protect BOTH expressive talking-heads AND active continuous physical/product demos!
    protected_talking_head = (
        archetype == "TALKING_HEAD_STORY"
        and layer3.prosody.expressiveness_label == "EXPRESSIVE"
    )
    active_physical_demo = (
        float(np.mean(sec_subj)) >= 0.35
        and int(np.sum(sec_subj >= 0.35)) >= max(2, int(n_secs * 0.4))
    )
    habituation_secs: set[int] = set()
    streak_start = -1
    for sec in range(n_secs):
        ctrl_zoom = (
            l2.timeseries_1s[sec].controlled_zoom
            if sec < len(l2.timeseries_1s)
            else 0.0
        )
        sec_has_live_action = sec_subj[sec] >= 0.35 or (ctrl_zoom >= 0.25 and sec_mdiff[sec] >= 0.8)
        if sec_dkl[sec] < HABITUATION_DKL_FLOOR and not sec_has_live_action:
            if streak_start < 0:
                streak_start = sec
        else:
            if streak_start >= 0 and (sec - streak_start) >= HABITUATION_MIN_STREAK_SEC:
                for s in range(streak_start + 3, sec):
                    habituation_secs.add(s)
            streak_start = -1
    if streak_start >= 0 and (n_secs - streak_start) >= HABITUATION_MIN_STREAK_SEC:
        for s in range(streak_start + 3, n_secs):
            habituation_secs.add(s)

    if habituation_secs and not protected_talking_head and not active_physical_demo:
        h_lo = float(min(habituation_secs) - 3)
        h_hi = min(meta.duration_sec, float(max(habituation_secs) + 1))
        diagnostics.append(
            DiagnosticEvent(
                code="NEURAL_HABITUATION_DECAY",
                layer="layer4_psychophysics",
                severity="WARN",
                title="This shot stays visually unchanged too long — eyes may drift",
                detail=(
                    f"The picture looks nearly identical for {len(habituation_secs) + 3}s straight with little motion, "
                    "which is when viewers start losing focus."
                ),
                start_sec=max(0.0, h_lo),
                end_sec=round(h_hi, 2),
                capcut_tc_in=seconds_to_capcut_tc(max(0.0, h_lo), meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(h_hi, meta.fps),
                capcut_action_recipe=(
                    f"In CapCut around {seconds_to_capcut_tc(max(0.0, h_lo + 2.5), meta.fps)}: "
                    "Add a quick cutaway, a clean text pop, or a gentle 108% zoom to refresh the screen."
                ),
                metrics={"habituation_decay_seconds": len(habituation_secs)},
            )
        )

    # ------------------------------------------------------------------
    # 3. Lagged Audio-Visual Coherence (rho_AV across +-150ms)
    # ------------------------------------------------------------------
    if n_frames >= 2:
        centroid_vel = np.zeros(n_frames, dtype=np.float32)
        centroid_vel[1:] = np.hypot(np.diff(cx_arr), np.diff(cy_arr)) * SENSORY_SAMPLE_FPS
        centroid_vel[cut_arr > 0.5] = 0.0
        # Include hard-cut impulses so beat-synced cuts reinforce audio-visual sync cleanly
        vis_vel = subj_arr + 4.0 * centroid_vel + 2.0 * dkl_arr + 2.5 * cut_arr
    else:
        vis_vel = np.zeros(max(1, n_frames), dtype=np.float32)

    aud_10fps = _compute_audio_10fps_energy(wav_path, n_frames)
    rho_av, lag_ms, av_coherence_score = compute_lagged_av_coherence(vis_vel, aud_10fps)

    if (
        phase1.layer1_hygiene.audio_metrics.has_audio
        and meta.duration_sec >= 6.0
        and l2.mean_subject_motion >= 0.45
        and rho_av < 0.04
    ):
        diagnostics.append(
            DiagnosticEvent(
                code="WALLPAPER_BROLL_DESYNC",
                layer="layer4_psychophysics",
                severity="WARN",
                title="Your cuts and movement feel out of sync with the sound",
                detail=(
                    "Visual changes aren't landing with the music beats or vocal emphasis, "
                    "which makes the footage feel like generic background B-roll."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in="00:00:00",
                capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Select your Music Track -> tap 'Beats' (Auto-generate beats) "
                    "and snap key cuts or zooms right onto the yellow beat dots."
                ),
                metrics={"av_mutual_corr_rho": rho_av, "optimal_lag_ms": lag_ms},
            )
        )

    # ------------------------------------------------------------------
    # 4. Weibull Discrete-Time Survival Curve S(t), Cliff t*, & Predicted APV
    # ------------------------------------------------------------------
    weibull_k = 0.72
    lambda_0 = 0.050

    dead_air_ranges = [(s.start_sec, s.end_sec, s.is_intro) for s in l2.dead_air_spans]
    rhetorical_keys = {
        (round(p.start_sec, 3), round(p.end_sec, 3)) for p in layer3.prosody.rhetorical_pauses
    }
    diag_by_code: dict[str, list[DiagnosticEvent]] = {}
    for ev in existing_diagnostics:
        diag_by_code.setdefault(ev.code, []).append(ev)

    def _code_active_at(code: str, sec: int) -> bool:
        return any(
            ev.start_sec <= (sec + 0.6) and ev.end_sec >= sec
            for ev in diag_by_code.get(code, [])
        )

    survival_pts: list[SurvivalCurvePoint] = []
    s_prob = 1.0
    steepest_drop = -1.0
    cliff_sec = 1
    cliff_reason = "early_hook_window"

    # Record t=0 anchor (100% initial feed impression) along with 1..T discrete steps
    for sec in range(n_secs):
        t_step = sec + 1
        delta_h0 = lambda_0 * ((t_step ** weibull_k) - ((t_step - 1) ** weibull_k))

        eta = 0.0
        reasons: list[tuple[float, str]] = []

        # Protective attention anchors (negative log-hazard)
        if sec <= 3 and layer3.narrative.hook_score >= 58.0:
            eta -= 0.50 * ((layer3.narrative.hook_score - 50.0) / 50.0)
        if layer3.prosody.expressiveness_label == "EXPRESSIVE":
            eta -= 0.26
        if any(
            lp.opened_at_sec <= sec and (lp.resolved_at_sec is None or lp.resolved_at_sec > sec)
            for lp in layer3.narrative.open_loops
        ):
            eta -= 0.22
        if sec_dkl[sec] >= 0.055 and not _code_active_at("OVER_EDIT_WHIPLASH", sec):
            eta -= 0.14
        if rho_av >= 0.22:
            eta -= 0.12

        # Destructive swipe hazards (positive log-hazard)
        if sec <= 2:
            if layer3.narrative.throat_clearing_detected:
                eta += 0.95
                reasons.append((0.95, "Slow greeting at the start"))
            elif layer3.narrative.hook_score < 45.0:
                eta += 0.58
                reasons.append((0.58, "Weak opening hook"))
            if layer3.narrative.cohort_status == "FAIL":
                eta += 0.65
                reasons.append((0.65, "Unclear topic in first 3 seconds"))

        for ds, de, is_intro in dead_air_ranges:
            if (round(ds, 3), round(de, 3)) in rhetorical_keys:
                continue
            if ds <= (sec + 0.8) and de >= sec:
                w_da = 1.45 if is_intro else 0.62
                eta += w_da
                reasons.append((w_da, "Silent gap at frame 1" if is_intro else "Awkward silent pause"))

        if sec in habituation_secs and not protected_talking_head and not active_physical_demo:
            eta += 0.55
            reasons.append((0.55, "Shot stays still too long"))

        if sec < len(layer3.cognitive_load.windows_1s):
            cli_val = layer3.cognitive_load.windows_1s[sec].cli_score
            if cli_val > 45.0:
                w_cli = 0.88 * ((cli_val - 45.0) / 55.0)
                eta += w_cli
                reasons.append((w_cli, "Too much text or motion at once"))

        if sec_hgaze[sec] > 0.86:
            w_gz = 0.42 * ((float(sec_hgaze[sec]) - 0.86) / 0.14)
            eta += w_gz
            reasons.append((w_gz, "Cluttered frame without a clear focus"))

        if sec in saccadic_secs:
            eta += 0.38
            reasons.append((0.38, "Jarring focal jump on cut"))

        if sec < len(l2.timeseries_1s) and l2.timeseries_1s[sec].camera_shake >= 1.8:
            eta += 0.68
            reasons.append((0.68, "Shaky handheld camera"))

        if _code_active_at("SAFEZONE_CAPTION_OCCLUSION", sec):
            eta += 0.46
            reasons.append((0.46, "Subtitle covered by app buttons"))

        if _code_active_at("PREMATURE_PAYOFF_OR_OUTRO_BLEED", sec):
            eta += 1.25
            reasons.append((1.25, "Early outro causes viewers to swipe"))

        if _code_active_at("CAPCUT_END_SLATE_DETECTED", sec):
            eta += 1.65
            reasons.append((1.65, "Default CapCut ending logo"))

        eta_clamped = max(-1.25, min(2.45, eta))
        h_t = 1.0 - math.exp(-delta_h0 * math.exp(eta_clamped))
        h_t = max(0.003, min(0.36, h_t))

        prev_s = s_prob
        s_prob = prev_s * (1.0 - h_t)
        drop_pct = (prev_s - s_prob) * 100.0
        if drop_pct > steepest_drop:
            steepest_drop = drop_pct
            cliff_sec = sec
            cliff_reason = max(reasons, key=lambda r: r[0])[1] if reasons else "Normal early scroll-off window"

        survival_pts.append(
            SurvivalCurvePoint(
                sec=sec,
                capcut_tc=seconds_to_capcut_tc(sec, meta.fps),
                survival_pct=round(s_prob * 100.0, 1),
                hazard_rate=round(h_t, 4),
                d_kl_surprise=round(float(sec_dkl[sec]), 4),
                gaze_entropy=round(float(sec_hgaze[sec]), 4),
                gaze_cx=round(float(sec_cx[sec]), 3),
                gaze_cy=round(float(sec_cy[sec]), 3),
            )
        )

    idx_3s = min(len(survival_pts) - 1, 2)  # end of 3rd second (sec=0,1,2 -> S(3))
    thumbstop_3s_pct = survival_pts[idx_3s].survival_pct if survival_pts else 0.0

    # Trapezoidal / midpoint integration of S(t) over [0, T] with S(0) = 100%
    prev_pct = 100.0
    area_sum = 0.0
    for pt in survival_pts:
        area_sum += 0.5 * (prev_pct + pt.survival_pct)
        prev_pct = pt.survival_pct
    raw_apv = area_sum / float(max(1, len(survival_pts)))

    # Seamless replay loop boost on tight <20s edits with clean exit retention
    loop_score = phase1.layer1_hygiene.safezone_summary.loop_continuity_score
    end_survival = survival_pts[-1].survival_pct if survival_pts else 0.0
    loop_boost = 0.0
    if (
        meta.duration_sec <= 20.0
        and loop_score >= 76.0
        and end_survival >= 60.0
        and not phase1.layer1_hygiene.safezone_summary.capcut_end_slate_detected
    ):
        loop_boost = min(6.5, ((loop_score - 75.0) / 25.0) * 6.5)

    predicted_apv_pct = round(min(115.0, raw_apv + loop_boost), 1)

    # ------------------------------------------------------------------
    # 5. Algorithmic 200-View Ghosting & Tier-1 Graduation Gate
    # ------------------------------------------------------------------
    denom_px = max(1.0, float(meta.width * meta.height) * meta.fps)
    bpp = round((meta.bitrate_mbps * 1_000_000.0) / denom_px, 4)

    # Temporal micro-entropy of frame-to-frame luma variations (catches static image burns)
    if mdiff_arr.size >= 4:
        hist_m, _ = np.histogram(np.clip(mdiff_arr, 0.0, 32.0), bins=8, range=(0.0, 32.0))
        pm = (hist_m.astype(np.float32) + 0.5) / float(np.sum(hist_m) + 4.0)
        micro_entropy = round(float(-np.sum(pm * np.log2(pm))), 3)
    else:
        micro_entropy = 1.0

    orig_score = 88.0
    # Only flag compression starvation on active high-motion footage (never clean static talking heads)
    if bpp < 0.015 and l2.mean_subject_motion >= 1.5:
        orig_score -= 18.0
    if micro_entropy < 0.65 and l2.mean_subject_motion < 0.15 and not layer3.asr.is_speech_driven:
        orig_score -= 20.0
    if phase1.layer1_hygiene.safezone_summary.watermark_detected:
        orig_score -= 45.0
    if phase1.layer1_hygiene.safezone_summary.capcut_end_slate_detected:
        orig_score -= 35.0
    orig_score = round(max(0.0, min(100.0, orig_score)), 1)

    req_apv = required_apv_for_duration(meta.duration_sec)
    apv_margin = round(predicted_apv_pct - req_apv, 1)

    ghost_flags: list[str] = []
    if phase1.layer1_hygiene.safezone_summary.watermark_detected:
        ghost_flags.append("THIRD_PARTY_WATERMARK_SUPPRESSION")
    if phase1.layer1_hygiene.safezone_summary.capcut_end_slate_detected:
        ghost_flags.append("CAPCUT_END_SLATE_WATERMARK")
    if layer3.narrative.cohort_status == "FAIL":
        ghost_flags.append("COHORT_SEMANTIC_VACUUM")
    if thumbstop_3s_pct < 68.0:
        ghost_flags.append("SUB_68PCT_THUMBSTOP_HOLD")
    if predicted_apv_pct < req_apv:
        ghost_flags.append("APV_BELOW_TIER1_CURVE")
    if orig_score < 55.0:
        ghost_flags.append("LOW_ORIGINALITY_OR_BITRATE_ENTROPY")

    has_watermark_poison = (
        phase1.layer1_hygiene.safezone_summary.watermark_detected
        or phase1.layer1_hygiene.safezone_summary.capcut_end_slate_detected
    )

    if (
        predicted_apv_pct >= req_apv
        and thumbstop_3s_pct >= 68.0
        and layer3.narrative.cohort_status != "FAIL"
        and not has_watermark_poison
    ):
        verdict: AlgorithmicVerdict = "CLEARED_FOR_EXPANSION"
    elif (
        predicted_apv_pct >= (req_apv - 8.0)
        and thumbstop_3s_pct >= 58.0
        and layer3.narrative.cohort_status != "FAIL"
        and not phase1.layer1_hygiene.safezone_summary.watermark_detected
    ):
        verdict = "BORDERLINE_SEED_TEST"
    else:
        verdict = "HIGH_200_VIEW_STALL_RISK"

    cliff_tc = seconds_to_capcut_tc(cliff_sec, meta.fps)
    if verdict == "CLEARED_FOR_EXPANSION":
        plain_summary = (
            f"Strong viewer flow from start to finish — keep an eye on {cliff_tc} ({cliff_reason.lower()})."
        )
    elif verdict == "BORDERLINE_SEED_TEST":
        plain_summary = (
            f"Borderline pacing — tightening {cliff_tc} ({cliff_reason.lower()}) will help hold more viewers."
        )
    else:
        plain_summary = (
            f"High swipe-away risk around {cliff_tc} ({cliff_reason.lower()}) — fix the top items below before posting."
        )

    gap_summary = plain_summary

    if verdict == "HIGH_200_VIEW_STALL_RISK":
        diagnostics.append(
            DiagnosticEvent(
                code="ALGORITHMIC_200_VIEW_STALL_RISK",
                layer="layer4_psychophysics",
                severity="HIGH",
                title="Viewers are likely to swipe away before your video builds momentum",
                detail=f"Biggest drop-off moment is at {cliff_tc} ({cliff_reason}).",
                start_sec=float(cliff_sec),
                end_sec=round(min(meta.duration_sec, float(cliff_sec + 2)), 2),
                capcut_tc_in=cliff_tc,
                capcut_tc_out=seconds_to_capcut_tc(min(meta.duration_sec, float(cliff_sec + 2)), meta.fps),
                capcut_action_recipe=(
                    f"In CapCut at {cliff_tc}: Fix '{cliff_reason}' and tighten the first 3 seconds so viewers stay past the hook."
                ),
                metrics={
                    "dropoff_cliff_sec": cliff_sec,
                    "flags": ghost_flags,
                },
            )
        )

    report = PsychophysicsReport(
        mean_gaze_entropy=mean_h_gaze,
        gaze_lock_score=gaze_lock_score,
        saccadic_jumps=saccadic_jumps,
        mean_d_kl_surprise=mean_dkl,
        habituation_decay_seconds=len(habituation_secs),
        av_mutual_corr_rho=rho_av,
        av_optimal_lag_ms=lag_ms,
        av_coherence_score=av_coherence_score,
        bits_per_pixel=bpp,
        temporal_micro_entropy=micro_entropy,
        originality_score=orig_score,
        thumbstop_3s_pct=thumbstop_3s_pct,
        predicted_apv_pct=predicted_apv_pct,
        required_apv_pct=req_apv,
        apv_margin_pct=apv_margin,
        dropoff_cliff_sec=cliff_sec,
        dropoff_cliff_tc=cliff_tc,
        dropoff_cliff_drop_pct=round(max(0.0, steepest_drop), 2),
        dropoff_cliff_reason=cliff_reason,
        algorithmic_verdict=verdict,
        verdict_gap_summary=gap_summary,
        plain_verdict_summary=plain_summary,
        ghosting_risk_flags=ghost_flags,
        survival_curve_1s=survival_pts,
    )
    return report, diagnostics
