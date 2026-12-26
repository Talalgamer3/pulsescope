/**
 * Frame-accurate conversion matching Python `pulsescope.utils.timecode.seconds_to_capcut_tc`.
 * Formats decimal seconds into CapCut playhead timecode `MM:SS:FF`.
 */
export function secondsToCapCutTC(seconds: number, fps = 30): string {
  const t = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  const fpsInt = Math.max(1, Math.round(fps || 30));
  const wholeSec = Math.floor(t + 1e-9);
  const frac = wholeSec > Math.floor(t) ? 0 : Math.max(0, t - Math.floor(t));
  const minutes = Math.floor(wholeSec / 60);
  const secs = wholeSec % 60;
  const frame = Math.min(fpsInt - 1, Math.floor(frac * fpsInt + 1e-9));

  const mm = String(minutes).padStart(2, "0");
  const ss = String(secs).padStart(2, "0");
  const ff = String(frame).padStart(2, "0");
  return `${mm}:${ss}:${ff}`;
}

/**
 * Format decimal seconds in unambiguous short-form notation (`0:04.0`, `1:12.5`).
 */
export function formatShortSec(seconds: number): string {
  const t = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  const mins = Math.floor(t / 60);
  const rem = t - mins * 60;
  const fixed = rem.toFixed(1).padStart(4, "0");
  return `${mins}:${fixed}`;
}

/**
 * Format a `[startSec, endSec]` span as `0:04.0–0:06.5`.
 */
export function formatShortRange(startSec: number, endSec: number): string {
  const s0 = formatShortSec(startSec);
  const s1 = formatShortSec(Math.max(startSec, endSec));
  return s0 === s1 ? s0 : `${s0}–${s1}`;
}
