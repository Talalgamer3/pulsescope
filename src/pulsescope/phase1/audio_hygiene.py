"""Layer 1B: EBU R128 loudness, true-peak clipping, and vocal-vs-BGM SNR audit."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from pulsescope.config import (
    DEFAULT_THREADS,
    LUFS_OVER_COMPRESSED,
    LUFS_TOO_QUIET,
    TRUE_PEAK_CLIP_DBTP,
    VOCAL_SNR_MIN_DB,
)
from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase1_models import AudioMetrics, InputMeta
from pulsescope.utils.ffmpeg_runner import extract_mono_wav_16k, resolve_binary
from pulsescope.utils.timecode import seconds_to_capcut_tc

_RE_SUMMARY = re.compile(r"Summary:\s*([\s\S]+)$", re.IGNORECASE)
_RE_INTEGRATED = re.compile(r"\bI:\s*([+-]?\d+(?:\.\d+)?)\s*LUFS", re.IGNORECASE)
_RE_LRA = re.compile(r"\bLRA:\s*([+-]?\d+(?:\.\d+)?)\s*LU\b", re.IGNORECASE)
_RE_PEAK = re.compile(r"\bPeak:\s*([+-]?\d+(?:\.\d+)?)\s*dBFS", re.IGNORECASE)


def _extract_wav_and_ebur128(
    video_path: Path,
    wav_output_path: Path,
) -> tuple[bool, float | None, float | None, float | None]:
    """Single-pass FFmpeg: measure EBU R128 loudness & true peak while writing 16 kHz mono WAV."""
    ffmpeg = resolve_binary("ffmpeg")
    cmd = [
        str(ffmpeg),
        "-y",
        "-nostdin",
        "-nostats",
        "-threads",
        str(DEFAULT_THREADS),
        "-i",
        str(video_path),
        "-vn",
        "-af",
        "ebur128=peak=true",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-acodec",
        "pcm_s16le",
        str(wav_output_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    has_wav = res.returncode == 0 and wav_output_path.is_file() and wav_output_path.stat().st_size > 44
    if not has_wav:
        return False, None, None, None

    stderr = res.stderr or ""
    match_sum = _RE_SUMMARY.search(stderr)
    block = match_sum.group(1) if match_sum else stderr

    i_match = _RE_INTEGRATED.search(block)
    lra_match = _RE_LRA.search(block)
    pk_match = _RE_PEAK.search(block)

    lufs = float(i_match.group(1)) if i_match else None
    lra = float(lra_match.group(1)) if lra_match else None
    peak = float(pk_match.group(1)) if pk_match else None
    return True, lufs, lra, peak


def _compute_vocal_band_snr_db(wav_path: Path) -> float | None:
    """Compare voice band (180-3600 Hz) vs sub-bass (40-145 Hz) + high cymbal (4500-7800 Hz)."""
    try:
        sr, data = wavfile.read(str(wav_path))
    except Exception:
        return None
    if data.size < sr // 4:
        return None

    samples = data.astype(np.float32) / 32768.0
    if samples.ndim > 1:
        samples = samples.mean(axis=1)

    nyq = 0.5 * sr
    # 180-3600 Hz covers both female/male voice fundamentals & vocal clarity formants,
    # while 40-145 Hz isolates sub-bass/kick drums and 4500-7800 Hz isolates bright BGM shimmer.
    sos_speech = butter(4, [180.0 / nyq, min(3600.0, nyq - 200.0) / nyq], btype="bandpass", output="sos")
    sos_low = butter(4, [40.0 / nyq, 145.0 / nyq], btype="bandpass", output="sos")
    sos_high = butter(4, [4500.0 / nyq, min(7800.0, nyq - 100.0) / nyq], btype="bandpass", output="sos")

    speech_sig = sosfilt(sos_speech, samples)
    low_sig = sosfilt(sos_low, samples)
    high_sig = sosfilt(sos_high, samples)

    win = max(1, int(sr * 0.10))
    n_win = samples.size // win
    if n_win == 0:
        return None

    trimmed = samples[: n_win * win].reshape(n_win, win)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    rms_db = 20.0 * np.log10(rms)
    active_mask = rms_db > -42.0
    if not np.any(active_mask):
        return None

    sp_w = speech_sig[: n_win * win].reshape(n_win, win)[active_mask]
    lo_w = low_sig[: n_win * win].reshape(n_win, win)[active_mask]
    hi_w = high_sig[: n_win * win].reshape(n_win, win)[active_mask]

    sp_energy = float(np.mean(sp_w * sp_w))
    # Sum independent band powers cleanly instead of summing correlated waveforms
    oob_energy = float(np.mean(lo_w * lo_w)) + float(np.mean(hi_w * hi_w))
    if sp_energy < 1e-10 and oob_energy < 1e-10:
        return None
    snr = 10.0 * np.log10((sp_energy + 1e-12) / (oob_energy + 1e-12))
    return round(float(np.clip(snr, -30.0, 40.0)), 2)


def inspect_audio_hygiene(
    video_path: Path,
    meta: InputMeta,
    wav_output_path: Path,
) -> tuple[AudioMetrics, list[DiagnosticEvent], Path | None]:
    """Audit loudness, true peak, vocal clarity, and extract 16 kHz mono WAV."""
    diagnostics: list[DiagnosticEvent] = []
    tc_start = seconds_to_capcut_tc(0.0, meta.fps)
    tc_end = seconds_to_capcut_tc(meta.duration_sec, meta.fps)

    has_wav, lufs, lra, true_peak = _extract_wav_and_ebur128(video_path, wav_output_path)
    if not has_wav:
        diagnostics.append(
            DiagnosticEvent(
                code="NO_AUDIO_STREAM",
                layer="layer1_hygiene",
                severity="CRITICAL",
                title="This video has no sound track",
                detail="Viewers scroll past silent videos almost instantly unless you plan to add trending sound inside TikTok or Reels.",
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Add your voiceover or background music track, then turn on "
                    "'Loudness normalization' under Audio -> Basic (skip this if you will add sound inside TikTok/Reels)."
                ),
            )
        )
        return AudioMetrics(has_audio=False), diagnostics, None

    snr_db = _compute_vocal_band_snr_db(wav_output_path)

    metrics = AudioMetrics(
        has_audio=True,
        integrated_lufs=round(lufs, 2) if lufs is not None else None,
        true_peak_dbtp=round(true_peak, 2) if true_peak is not None else None,
        lra_lu=round(lra, 2) if lra is not None else None,
        speech_to_bgm_snr_db=snr_db,
    )

    if lufs is not None and lufs < LUFS_TOO_QUIET:
        diagnostics.append(
            DiagnosticEvent(
                code="AUDIO_TOO_QUIET",
                layer="layer1_hygiene",
                severity="HIGH",
                title="Your audio is too quiet for mobile feeds",
                detail=(
                    "Your clip sounds noticeably softer than neighboring videos on TikTok and Reels, "
                    "which makes viewers lose energy in the first second."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Click your video/voice track -> Audio -> Basic -> turn ON 'Loudness normalization' "
                    "and raise Volume slightly if needed."
                ),
                metrics={"integrated_lufs": round(lufs, 2), "target_lufs": -14.0},
            )
        )
    elif lufs is not None and lufs > LUFS_OVER_COMPRESSED:
        diagnostics.append(
            DiagnosticEvent(
                code="AUDIO_OVER_COMPRESSED",
                layer="layer1_hygiene",
                severity="WARN",
                title="Your audio is pushed too loud and may get squashed",
                detail=(
                    "TikTok and Reels automatically turn down overly loud tracks, which flattens the punch of your voice and sound effects."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Lower your main audio volume by 3 to 4 dB, or turn ON 'Loudness normalization' under Audio -> Basic."
                ),
                metrics={"integrated_lufs": round(lufs, 2), "target_lufs": -14.0},
            )
        )

    if true_peak is not None and true_peak > TRUE_PEAK_CLIP_DBTP:
        diagnostics.append(
            DiagnosticEvent(
                code="TRUE_PEAK_CLIPPING",
                layer="layer1_hygiene",
                severity="HIGH",
                title="Sharp audio spikes will distort on phone speakers",
                detail=(
                    "Loud audio peaks hit maximum volume and crackle after TikTok or Instagram compresses your video."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Lower loud sound effects or voice peaks by 2 dB (Audio -> Basic -> Volume) "
                    "or turn ON 'Loudness normalization'."
                ),
                metrics={"true_peak_dbtp": round(true_peak, 2), "ceiling_dbtp": -1.0},
            )
        )

    if snr_db is not None and snr_db < VOCAL_SNR_MIN_DB:
        diagnostics.append(
            DiagnosticEvent(
                code="VOCAL_DROWNED_BY_BGM",
                layer="layer1_hygiene",
                severity="HIGH",
                title="Background music is overpowering your voice",
                detail=(
                    "Heavy bass or loud music makes spoken words hard to hear on phone speakers, causing viewers to swipe away."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in=tc_start,
                capcut_tc_out=tc_end,
                capcut_action_recipe=(
                    "In CapCut: Click your Music Track -> lower Volume to -16 dB or -20 dB; "
                    "click your Voice Track -> turn ON 'Enhance voice' (around 35%)."
                ),
                metrics={"speech_to_bgm_snr_db": snr_db},
            )
        )

    return metrics, diagnostics, wav_output_path
