"""Stage 3C: Deterministic per-second Cognitive Load Index (CLI_t) & CapCut caption audit."""

from __future__ import annotations

import math
import re

import numpy as np
from rapidfuzz import fuzz

from pulsescope.schemas.common import DiagnosticEvent
from pulsescope.schemas.phase1_models import InputMeta, Layer2Report, OCRFrameObservation
from pulsescope.schemas.phase2_models import (
    ASRReport,
    CognitiveLoadReport,
    CognitiveWindow,
    LoadBand,
)
from pulsescope.utils.timecode import seconds_to_capcut_tc

# Unicode word tokenizer: preserves English, French accents, Arabic, Spanish, etc.
_RE_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


def _clean_tokens(text: str) -> list[str]:
    return _RE_TOKEN.findall(text.lower())


def analyze_cognitive_load(
    meta: InputMeta,
    ocr_timeline: list[OCRFrameObservation],
    layer2: Layer2Report,
    asr: ASRReport,
) -> tuple[CognitiveLoadReport, list[DiagnosticEvent]]:
    """Compute per-second Cognitive Load Index CLI_t in [0, 100] and CapCut caption alerts."""
    n_secs = max(1, int(math.ceil(meta.duration_sec)))
    windows: list[CognitiveWindow] = []
    diagnostics: list[DiagnosticEvent] = []

    # Group valid OCR observations by integer second and exact sampled frame time
    ocr_by_sec: list[list[OCRFrameObservation]] = [[] for _ in range(n_secs)]
    for obs in ocr_timeline:
        if obs.text == "[VISUAL_TEXT]":
            continue
        s = min(n_secs - 1, int(obs.time_sec))
        ocr_by_sec[s].append(obs)

    prev_ocr_tokens: set[str] = set()
    overload_secs: list[int] = []
    elevated_secs: list[int] = []
    wall_of_text_secs: list[tuple[int, int]] = []
    sluggish_secs: list[int] = []
    sync_samples: list[float] = []
    max_words_screen = 0

    cut_times = [c.time_sec for c in layer2.shot_cuts]

    for sec in range(n_secs):
        # 1. Rolling 3.0s auditory speech velocity (WPM_t)
        w_lo = max(0.0, sec - 1.0)
        w_hi = min(meta.duration_sec, sec + 2.0)
        win_dur = max(0.5, w_hi - w_lo)
        spoken_in_3s = [
            w for w in asr.words if w.end_sec >= w_lo and w.start_sec <= w_hi
        ]
        wpm_t = (len(spoken_in_3s) / win_dur) * 60.0 if asr.is_speech_driven else 0.0
        l_speech = min(35.0, 35.0 * max(0.0, wpm_t - 190.0) / 70.0)

        # Track sluggish speech inside active spoken intervals (skip intro/outro edge)
        spoken_this_sec = [
            w for w in asr.words if w.end_sec >= sec and w.start_sec <= (sec + 1.0)
        ]
        if asr.is_speech_driven and spoken_this_sec and 1 <= sec < (n_secs - 1) and 1.0 < wpm_t < 105.0:
            sluggish_secs.append(sec)

        # 2. CapCut simultaneous caption density & new OCR words/sec
        obs_list = ocr_by_sec[sec]
        by_frame_ts: dict[float, int] = {}
        cur_ocr_tokens: list[str] = []
        for obs in obs_list:
            toks = _clean_tokens(obs.text)
            by_frame_ts[obs.time_sec] = by_frame_ts.get(obs.time_sec, 0) + len(toks)
            cur_ocr_tokens.extend(toks)

        words_on_screen = max(by_frame_ts.values()) if by_frame_ts else 0
        max_words_screen = max(max_words_screen, words_on_screen)
        cur_token_set = set(cur_ocr_tokens)
        new_ocr_wps = float(len(cur_token_set - prev_ocr_tokens))
        prev_ocr_tokens = cur_token_set

        l_ocr = min(
            30.0,
            6.0 * max(0.0, words_on_screen - 5.0) + 5.0 * max(0.0, new_ocr_wps - 4.0),
        )
        if words_on_screen >= 9:
            wall_of_text_secs.append((sec, words_on_screen))

        # 3. Dual-channel split-attention penalty (ASR vs OCR desync)
        spoken_near = [
            w.word for w in asr.words if w.end_sec >= (sec - 0.5) and w.start_sec <= (sec + 1.5)
        ]
        if asr.is_speech_driven and len(spoken_near) >= 2 and len(cur_ocr_tokens) >= 3:
            spoken_str = " ".join(_clean_tokens(" ".join(spoken_near)))
            ocr_str = " ".join(cur_ocr_tokens)
            sync_sim = float(fuzz.token_set_ratio(spoken_str, ocr_str)) / 100.0
            sync_samples.append(sync_sim)
            l_desync = 25.0 * max(0.0, 0.75 - sync_sim) / 0.75
        else:
            sync_sim = 1.0
            l_desync = 0.0

        # 4. Rolling 2.0s visual cut density
        cuts_2s = sum(1 for ct in cut_times if (sec - 0.5) <= ct <= (sec + 1.5))
        l_cut = 10.0 * max(0, cuts_2s - 2)

        cli_t = round(min(100.0, l_speech + l_ocr + l_desync + l_cut), 1)
        if cli_t > 70.0:
            band: LoadBand = "OVERLOAD"
            overload_secs.append(sec)
        elif cli_t > 45.0:
            band = "ELEVATED"
            elevated_secs.append(sec)
        else:
            band = "OPTIMAL"

        windows.append(
            CognitiveWindow(
                sec=sec,
                wpm=round(wpm_t, 1),
                words_on_screen=words_on_screen,
                new_ocr_wps=round(new_ocr_wps, 1),
                asr_ocr_sync=round(sync_sim, 3),
                cli_score=cli_t,
                load_band=band,
            )
        )

    # Emit grouped diagnostics
    if wall_of_text_secs:
        first_s = wall_of_text_secs[0][0]
        last_s = min(meta.duration_sec, float(wall_of_text_secs[-1][0] + 1))
        peak_words = max(w for _, w in wall_of_text_secs)
        diagnostics.append(
            DiagnosticEvent(
                code="CAPCUT_CAPTION_WALL_OF_TEXT",
                layer="layer3_cognitive",
                severity="HIGH",
                title="Too many words appear on screen at once",
                detail=(
                    f"Up to {peak_words} words show up simultaneously. Dense blocks of text feel like homework "
                    "and pull viewers' eyes away from the action."
                ),
                start_sec=float(first_s),
                end_sec=round(last_s, 2),
                capcut_tc_in=seconds_to_capcut_tc(first_s, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(last_s, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Open Captions -> split long subtitle blocks (press Enter inside the caption box) "
                    "so only 2 to 4 words appear on screen at a time."
                ),
                metrics={"max_words_on_screen": peak_words, "flagged_seconds": len(wall_of_text_secs)},
            )
        )

    if overload_secs:
        s0 = float(overload_secs[0])
        s1 = min(meta.duration_sec, float(overload_secs[-1] + 1))
        peak_cli = max(w.cli_score for w in windows)
        diagnostics.append(
            DiagnosticEvent(
                code="COGNITIVE_OVERLOAD_SPIKE",
                layer="layer3_cognitive",
                severity="HIGH",
                title="Too much happening at once — viewers can't keep up",
                detail=(
                    f"For {len(overload_secs)}s, fast talking, crowded or mismatched on-screen text, and quick cuts "
                    "compete for attention at the same time."
                ),
                start_sec=s0,
                end_sec=round(s1, 2),
                capcut_tc_in=seconds_to_capcut_tc(s0, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(s1, meta.fps),
                capcut_action_recipe=(
                    f"In CapCut at {seconds_to_capcut_tc(s0, meta.fps)}: Keep captions to 2–4 words matching "
                    "what you're actually saying, and remove competing text stickers."
                ),
                metrics={"peak_cli": peak_cli, "overload_seconds": len(overload_secs)},
            )
        )
    elif len(elevated_secs) >= 3:
        s0 = float(elevated_secs[0])
        s1 = min(meta.duration_sec, float(elevated_secs[-1] + 1))
        diagnostics.append(
            DiagnosticEvent(
                code="ELEVATED_COGNITIVE_LOAD",
                layer="layer3_cognitive",
                severity="WARN",
                title="Busy text and pacing make this section harder to follow",
                detail=(
                    f"Across {len(elevated_secs)}s, viewers have to read and process a lot at once; "
                    "shorter captions will keep more people watching."
                ),
                start_sec=s0,
                end_sec=round(s1, 2),
                capcut_tc_in=seconds_to_capcut_tc(s0, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(s1, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Sync your Auto Captions cleanly to your voice and simplify extra text overlays."
                ),
                metrics={"elevated_seconds": len(elevated_secs)},
            )
        )

    if len(sluggish_secs) >= 4:
        s0 = float(sluggish_secs[0])
        s1 = min(meta.duration_sec, float(sluggish_secs[-1] + 1))
        diagnostics.append(
            DiagnosticEvent(
                code="SLUGGISH_SPEECH_PACING",
                layer="layer3_cognitive",
                severity="WARN",
                title="Your speaking pace slows down too much here",
                detail=(
                    f"Slow delivery across {len(sluggish_secs)}s can make impatient viewers swipe before your point lands."
                ),
                start_sec=s0,
                end_sec=round(s1, 2),
                capcut_tc_in=seconds_to_capcut_tc(s0, meta.fps),
                capcut_tc_out=seconds_to_capcut_tc(s1, meta.fps),
                capcut_action_recipe=(
                    "In CapCut: Select your clip -> Speed -> Normal -> bump speed to 1.1x with 'Keep pitch' ON, "
                    "or trim dead gaps with Auto Cut."
                ),
                metrics={"sluggish_seconds": len(sluggish_secs), "mean_wpm": asr.mean_wpm},
            )
        )

    cli_vals = [w.cli_score for w in windows]
    report = CognitiveLoadReport(
        mean_cli=round(float(np.mean(cli_vals)), 1) if cli_vals else 0.0,
        peak_cli=round(float(np.max(cli_vals)), 1) if cli_vals else 0.0,
        overload_seconds=len(overload_secs),
        max_words_on_screen=max_words_screen,
        mean_asr_ocr_sync=round(float(np.mean(sync_samples)), 3) if sync_samples else 1.0,
        windows_1s=windows,
    )
    return report, diagnostics
