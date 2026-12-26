"""Stage 3B: Pure-NumPy/SciPy acoustic F0 prosody & rhetorical pause reclassification."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase1_models import DeadAirSpan, InputMeta
from pulsescope.schemas.phase2_models import ASRReport, ExpressivenessLabel, ProsodyReport
from pulsescope.utils.timecode import seconds_to_capcut_tc

_RHETORICAL_TRIGGER_WORDS = frozenset(
    {
        "but",
        "until",
        "except",
        "truth",
        "however",
        "wrong",
        "actually",
        "secret",
        "mistake",
        "mistakes",
        "why",
        "how",
        "what",
        "catch",
        "problem",
        "really",
        "instead",
        "never",
        "stop",
        "reason",
        "worse",
        "shocking",
        "here",
    }
)


def _extract_f0_series(wav_path: Path) -> tuple[np.ndarray, np.ndarray, float]:
    """Return `(frame_times_sec, f0_hz_or_nan, voiced_frame_ratio)` over 8 kHz frames."""
    sr, data = wavfile.read(str(wav_path))
    if data.size < sr // 4:
        return np.array([], dtype=np.float32), np.array([], dtype=np.float32), 0.0

    samples = data.astype(np.float32) / 32768.0
    if samples.ndim > 1:
        samples = samples.mean(axis=1)

    # Anti-alias lowpass then decimate 16 kHz -> 8 kHz for fast low-RAM autocorrelation
    if sr >= 16000:
        step = max(1, sr // 8000)
        nyq = 0.5 * sr
        sos_aa = butter(4, min(3500.0, nyq - 100.0) / nyq, btype="lowpass", output="sos")
        samples = sosfilt(sos_aa, samples)[::step]
        sr_eff = sr / float(step)
    else:
        sr_eff = float(sr)

    nyq_eff = 0.5 * sr_eff
    sos_bp = butter(4, [75.0 / nyq_eff, min(400.0, nyq_eff - 50.0) / nyq_eff], btype="bandpass", output="sos")
    bp = sosfilt(sos_bp, samples)

    win = max(64, int(round(0.040 * sr_eff)))  # 40 ms
    hop = max(32, int(round(0.020 * sr_eff)))  # 20 ms
    n_frames = max(0, (bp.size - win) // hop + 1)
    if n_frames == 0:
        return np.array([], dtype=np.float32), np.array([], dtype=np.float32), 0.0

    lag_min = max(2, int(math.floor(sr_eff / 400.0)))
    lag_max = min(win - 2, int(math.ceil(sr_eff / 75.0)))

    times = np.empty(n_frames, dtype=np.float32)
    f0_vals = np.full(n_frames, np.nan, dtype=np.float32)
    active_count = 0
    voiced_count = 0

    for k in range(n_frames):
        s0 = k * hop
        seg_raw = samples[s0 : s0 + win]
        times[k] = (s0 + 0.5 * win) / sr_eff
        rms = float(np.sqrt(np.mean(seg_raw * seg_raw) + 1e-12))
        if 20.0 * math.log10(rms) < -38.0:
            continue
        active_count += 1

        seg = bp[s0 : s0 + win]
        seg = seg - float(np.mean(seg))
        energy = float(np.dot(seg, seg))
        if energy < 1e-9:
            continue

        # Normalized autocorrelation via FFT (O(N log N))
        n_fft = 1 << (2 * win - 1).bit_length()
        spec = np.fft.rfft(seg, n=n_fft)
        ac = np.fft.irfft(spec * np.conj(spec), n=n_fft)[:win]
        ac_norm = ac / (ac[0] + 1e-12)

        sub = ac_norm[lag_min : lag_max + 1]
        if sub.size < 3:
            continue
        rel_idx = int(np.argmax(sub))
        peak_val = float(sub[rel_idx])
        if peak_val < 0.35:
            continue

        peak_lag = float(lag_min + rel_idx)
        # Parabolic sub-sample peak refinement
        if 0 < rel_idx < (sub.size - 1):
            y0, y1, y2 = float(sub[rel_idx - 1]), float(sub[rel_idx]), float(sub[rel_idx + 1])
            denom = y0 - 2.0 * y1 + y2
            if abs(denom) > 1e-9:
                peak_lag += 0.5 * (y0 - y2) / denom

        if peak_lag > 0:
            hz = sr_eff / peak_lag
            if 75.0 <= hz <= 400.0:
                f0_vals[k] = hz
                voiced_count += 1

    voiced_ratio = voiced_count / float(max(1, active_count))
    return times, f0_vals, round(float(voiced_ratio), 3)


def analyze_prosody_and_pauses(
    wav_path: Path | None,
    meta: InputMeta,
    asr: ASRReport,
    phase1_dead_air_spans: list[DeadAirSpan],
    phase1_diagnostics: list[DiagnosticEvent],
) -> tuple[ProsodyReport, list[DiagnosticEvent], set[tuple[float, float]]]:
    """Analyze voiced F0 expressiveness and reclassify rhetorical micro-pauses.

    Returns `(prosody_report, new_diagnostics, suppressed_dead_air_keys)`.
    """
    if (not asr.is_speech_driven) or wav_path is None or (not wav_path.is_file()):
        return (
            ProsodyReport(
                voiced_frame_ratio=0.0,
                median_f0_hz=None,
                pitch_std_semitones=0.0,
                prosody_score=50.0,
                expressiveness_label="NON_SPEECH",
                rhetorical_pauses=[],
            ),
            [],
            set(),
        )

    times, f0_vals, voiced_ratio = _extract_f0_series(wav_path)

    # Restrict F0 stats to frames overlapping spoken words when timestamps exist
    if asr.words and times.size > 0:
        word_mask = np.zeros(times.size, dtype=bool)
        for wt in asr.words:
            word_mask |= (times >= (wt.start_sec - 0.05)) & (times <= (wt.end_sec + 0.05))
        valid_mask = (~np.isnan(f0_vals)) & word_mask
        if int(np.count_nonzero(valid_mask)) < 8:
            valid_mask = ~np.isnan(f0_vals)
    else:
        valid_mask = ~np.isnan(f0_vals)

    valid_f0 = f0_vals[valid_mask]
    diagnostics: list[DiagnosticEvent] = []
    rhetorical_pauses: list[DeadAirSpan] = []
    suppressed_keys: set[tuple[float, float]] = set()

    if valid_f0.size < 6:
        return (
            ProsodyReport(
                voiced_frame_ratio=voiced_ratio,
                median_f0_hz=None,
                pitch_std_semitones=0.0,
                prosody_score=55.0,
                expressiveness_label="NEUTRAL",
                rhetorical_pauses=[],
            ),
            [],
            set(),
        )

    median_f0 = float(np.median(valid_f0))
    semitones = 12.0 * np.log2(valid_f0 / max(median_f0, 1.0))

    # IQR clipping removes octave-doubling/halving artifacts cleanly
    q1, q3 = float(np.percentile(semitones, 25)), float(np.percentile(semitones, 75))
    iqr = max(0.5, q3 - q1)
    clipped = semitones[(semitones >= q1 - 1.5 * iqr) & (semitones <= q3 + 1.5 * iqr)]
    if clipped.size < 4:
        clipped = semitones
    pitch_std = round(float(np.std(clipped)), 3)

    # Reclassify deliberate rhetorical pauses (0.38s - 0.70s)
    for span in phase1_dead_air_spans:
        if span.is_intro or not (0.38 <= span.duration_sec <= 0.70):
            continue
        prev_words = [
            w for w in asr.words if (span.start_sec - 0.85) <= w.end_sec <= (span.start_sec + 0.15)
        ]
        next_words = [
            w for w in asr.words if (span.end_sec - 0.10) <= w.start_sec <= (span.end_sec + 0.55)
        ]
        if not prev_words or not next_words:
            continue

        tail_tokens = prev_words[-2:]
        has_question = any("?" in w.word for w in tail_tokens)
        has_trigger_word = any(
            w.word.strip(".,!?;:\"'").lower() in _RHETORICAL_TRIGGER_WORDS for w in tail_tokens
        )

        # Check local pitch inflection > +2.5 semitones right before the pause
        pre_mask = (~np.isnan(f0_vals)) & (times >= span.start_sec - 0.40) & (times <= span.start_sec)
        has_pitch_rise = False
        if np.any(pre_mask):
            pre_st = 12.0 * np.log2(f0_vals[pre_mask] / max(median_f0, 1.0))
            has_pitch_rise = float(np.max(pre_st)) >= 2.5

        if has_question or has_trigger_word or has_pitch_rise:
            rhetorical_pauses.append(span)
            suppressed_keys.add((round(span.start_sec, 3), round(span.end_sec, 3)))
            diagnostics.append(
                DiagnosticEvent(
                    code="DRAMATIC_MICRO_PAUSE",
                    layer="layer3_cognitive",
                    severity="INFO",
                    title="Strong dramatic beat right before your reveal",
                    detail=(
                        f"Your {span.duration_sec:.2f}s pause at {span.capcut_tc_in} builds natural tension "
                        "before the next point — leave it in."
                    ),
                    start_sec=span.start_sec,
                    end_sec=span.end_sec,
                    capcut_tc_in=span.capcut_tc_in,
                    capcut_tc_out=span.capcut_tc_out,
                    capcut_action_recipe="Keep this dramatic beat — do NOT auto-trim this pause in CapCut.",
                    metrics={"duration_sec": span.duration_sec, "pitch_rise": has_pitch_rise},
                )
            )

    # Expressiveness label & 0..100 score
    if pitch_std < 1.35:
        label: ExpressivenessLabel = "MONOTONE"
        prosody_score = 25.0 + (pitch_std / 1.35) * 27.0
        diagnostics.append(
            DiagnosticEvent(
                code="MONOTONE_VOCAL_DELIVERY",
                layer="layer3_cognitive",
                severity="WARN",
                title="Flat vocal tone makes the story feel low-energy",
                detail=(
                    "Your voice stays on one flat pitch throughout this section, which makes mobile listeners tune out quickly."
                ),
                start_sec=0.0,
                end_sec=meta.duration_sec,
                capcut_tc_in=seconds_to_capcut_tc(0.0, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(meta.duration_sec, meta.fps),
                capcut_action_recipe=(
                    "Re-record your first 3 seconds with stronger emphasis on the stakes, "
                    "or add a subtle 105% zoom punch-in on your key words in CapCut."
                ),
                metrics={"pitch_std_semitones": pitch_std, "median_f0_hz": round(median_f0, 1)},
            )
        )
    elif pitch_std <= 2.20:
        label = "NEUTRAL"
        prosody_score = 55.0 + ((pitch_std - 1.35) / 0.85) * 23.0
    else:
        label = "EXPRESSIVE"
        prosody_score = 80.0 + min(16.0, ((pitch_std - 2.20) / 1.80) * 16.0)

    prosody_score = round(min(100.0, prosody_score + min(8.0, 4.0 * len(rhetorical_pauses))), 1)

    report = ProsodyReport(
        voiced_frame_ratio=voiced_ratio,
        median_f0_hz=round(median_f0, 1),
        pitch_std_semitones=pitch_std,
        prosody_score=prosody_score,
        expressiveness_label=label,
        rhetorical_pauses=rhetorical_pauses,
    )
    return report, diagnostics, suppressed_keys
