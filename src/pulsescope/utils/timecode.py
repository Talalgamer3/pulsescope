"""Frame-accurate conversion between seconds and CapCut MM:SS:FF playhead timecodes."""

from __future__ import annotations

import math


def seconds_to_capcut_tc(seconds: float, fps: float = 30.0) -> str:
    """Convert decimal seconds to CapCut playhead timecode `MM:SS:FF`.

    Formula (from PHASE_1_SPEC.md Section 2):
        MM = floor(t / 60)
        SS = floor(t % 60)
        FF = min(round(fps) - 1, floor((t - floor(t)) * round(fps)))
    """
    t = max(0.0, float(seconds))
    fps_int = max(1, int(round(fps)))
    whole_sec = int(math.floor(t + 1e-9))
    frac = max(0.0, t - math.floor(t))
    if whole_sec > int(math.floor(t)):
        # Snap values like 1.9999999999 cleanly to 00:02:00
        frac = 0.0
    minutes = whole_sec // 60
    secs = whole_sec % 60
    frame = min(fps_int - 1, int(math.floor(frac * fps_int + 1e-9)))
    return f"{minutes:02d}:{secs:02d}:{frame:02d}"


def capcut_tc_to_seconds(tc: str, fps: float = 30.0) -> float:
    """Convert CapCut `MM:SS:FF` timecode back into decimal seconds."""
    parts = tc.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"Expected MM:SS:FF timecode, got {tc!r}")
    minutes, secs, frames = (int(p) for p in parts)
    fps_int = max(1, int(round(fps)))
    return float(minutes * 60 + secs) + (frames / float(fps_int))
