"""Safe, low-RAM FFmpeg and FFprobe wrappers with streaming frame generators."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import psutil

from pulsescope.config import BIN_DIR, DEFAULT_THREADS


def resolve_binary(name: str) -> Path:
    """Locate ffmpeg/ffprobe in local ./bin, WinGet Links, or system PATH."""
    exe = f"{name}.exe" if sys.platform == "win32" else name
    local = BIN_DIR / exe
    if local.is_file():
        return local
    found = shutil.which(name)
    if found:
        return Path(found)
    if sys.platform == "win32":
        winget_base = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet"
        winget_link = winget_base / "Links" / exe
        if winget_link.is_file():
            return winget_link
        pkgs_dir = winget_base / "Packages"
        if pkgs_dir.is_dir():
            for match in pkgs_dir.glob(f"*FFmpeg*/**/bin/{exe}"):
                if match.is_file():
                    return match
    raise FileNotFoundError(
        f"Required binary '{name}' not found in {BIN_DIR} or system PATH. "
        "Run scripts/bootstrap_offline.ps1 first."
    )


def get_process_rss_mb() -> float:
    """Return current Python process Resident Set Size in megabytes."""
    return psutil.Process().memory_info().rss / (1024.0 * 1024.0)


def parse_fraction(raw: str | None, default: float = 0.0) -> float:
    """Safely parse FFprobe rational strings like '30000/1001' or '30/1'."""
    if not raw or raw in ("0/0", "N/A"):
        return default
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        try:
            den = float(den_s)
            return float(num_s) / den if den != 0.0 else default
        except ValueError:
            return default
    try:
        return float(raw)
    except ValueError:
        return default


def run_ffprobe_json(video_path: Path) -> dict[str, Any]:
    """Run ffprobe and return parsed format + streams JSON dictionary."""
    ffprobe = resolve_binary("ffprobe")
    cmd = [
        str(ffprobe),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not res.stdout.strip():
        raise RuntimeError(f"ffprobe failed on {video_path}: {res.stderr.strip()}")
    return json.loads(res.stdout)


def extract_mono_wav_16k(video_path: Path, wav_path: Path) -> bool:
    """Extract 16 kHz mono 16-bit PCM WAV; return False if no audio stream exists."""
    ffmpeg = resolve_binary("ffmpeg")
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
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-acodec",
        "pcm_s16le",
        str(wav_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size <= 44:
        return False
    return True


def stream_video_frames(
    video_path: Path,
    width: int,
    height: int,
    fps: float | None = None,
    pix_fmt: str = "bgr24",
    start_sec: float | None = None,
    duration_sec: float | None = None,
    max_frames: int | None = None,
    preserve_aspect: bool = True,
) -> Iterator[tuple[int, float, np.ndarray]]:
    """Stream decoded frames one at a time via FFmpeg pipe to cap RAM usage.

    Preserves original aspect ratio inside `(width, height)` via black padding when
    `preserve_aspect=True`, preventing 16:9 / 1:1 / 4:5 vertical distortion.
    Yields `(frame_index, timestamp_sec, frame_ndarray)`.
    """
    ffmpeg = resolve_binary("ffmpeg")
    channels = 1 if pix_fmt == "gray" else 3
    frame_bytes = width * height * channels

    vf_parts: list[str] = []
    if fps is not None and fps > 0:
        vf_parts.append(f"fps={fps:.4f}")
    if preserve_aspect:
        vf_parts.append(
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=fast_bilinear"
        )
        vf_parts.append(f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black")
    else:
        vf_parts.append(f"scale={width}:{height}:flags=fast_bilinear")

    cmd: list[str] = [
        str(ffmpeg),
        "-nostdin",
        "-threads",
        str(DEFAULT_THREADS),
        "-v",
        "error",
    ]
    if start_sec is not None and start_sec > 0:
        cmd.extend(["-ss", f"{start_sec:.3f}"])
    cmd.extend(["-i", str(video_path)])
    if duration_sec is not None and duration_sec > 0:
        cmd.extend(["-t", f"{duration_sec:.3f}"])
    cmd.extend(
        [
            "-an",
            "-sn",
            "-dn",
            "-vf",
            ",".join(vf_parts),
            "-f",
            "rawvideo",
            "-pix_fmt",
            pix_fmt,
            "pipe:1",
        ]
    )

    # Discard stderr cleanly to prevent OS pipe-buffer deadlocks on verbose/corrupt codecs
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=frame_bytes * 2,
    )
    assert proc.stdout is not None
    base_t = max(0.0, start_sec or 0.0)
    eff_fps = fps if (fps and fps > 0) else 30.0

    idx = 0
    try:
        while True:
            if max_frames is not None and idx >= max_frames:
                break
            raw = proc.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            if channels == 1:
                arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width)).copy()
            else:
                arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, channels)).copy()
            ts = base_t + (idx / eff_fps)
            yield idx, ts, arr
            idx += 1
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
