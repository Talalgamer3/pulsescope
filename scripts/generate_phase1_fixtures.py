"""Synthesize deterministic CapCut defect test fixtures via OpenCV + FFmpeg."""

from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from scipy.io import wavfile

from pulsescope.config import DEFAULT_THREADS, PROJECT_ROOT, configure_low_ram_threads
from pulsescope.utils.ffmpeg_runner import resolve_binary

FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures_phase1"


def _make_speech_band_audio(
    duration_sec: float,
    sr: int = 16000,
    target_rms: float = 0.16,
    leading_silence_sec: float = 0.0,
    clip_spikes: bool = False,
) -> np.ndarray:
    """Synthesize continuous speech-band (400-2200 Hz) modulated signal with exact traits."""
    n = int(round(duration_sec * sr))
    t = np.arange(n, dtype=np.float32) / float(sr)
    # Multi-harmonic speech-band carrier (strictly inside 300-3400 Hz -> high vocal SNR)
    carrier = (
        0.50 * np.sin(2.0 * np.pi * 480.0 * t)
        + 0.30 * np.sin(2.0 * np.pi * 1050.0 * t)
        + 0.20 * np.sin(2.0 * np.pi * 1850.0 * t)
    )
    # Natural syllable-like envelope (~4 Hz) that stays active above silence threshold
    env = 0.65 + 0.35 * np.sin(2.0 * np.pi * 4.0 * t)
    sig = carrier * env
    cur_rms = float(np.sqrt(np.mean(sig * sig) + 1e-12))
    sig = sig * (target_rms / cur_rms)

    if leading_silence_sec > 0.0:
        sil_n = min(n, int(round(leading_silence_sec * sr)))
        sig[:sil_n] = 0.0

    if clip_spikes:
        for spike_sec in (2.5, 6.0, 9.5):
            idx = int(spike_sec * sr)
            spike_len = int(0.015 * sr)
            if idx + spike_len < n:
                st = np.arange(spike_len, dtype=np.float32) / float(sr)
                sig[idx : idx + spike_len] = 0.998 * np.sin(2.0 * np.pi * 1000.0 * st)

    sig = np.clip(sig, -0.999, 0.999)
    return (sig * 32767.0).astype(np.int16)


def _encode_frames_with_audio(
    out_path: Path,
    wav_samples: np.ndarray,
    frame_generator,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    sr: int = 16000,
    extra_video_args: list[str] | None = None,
    vf: str | None = None,
) -> Path:
    """Pipe raw BGR24 frames + WAV into FFmpeg to produce exact test MP4 files."""
    ffmpeg = resolve_binary("ffmpeg")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="ps_fix_") as tmp:
        wav_path = Path(tmp) / "audio.wav"
        wavfile.write(str(wav_path), sr, wav_samples)

        cmd: list[str] = [
            str(ffmpeg),
            "-y",
            "-nostdin",
            "-threads",
            str(DEFAULT_THREADS),
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
            "-i",
            str(wav_path),
        ]
        if vf:
            cmd.extend(["-vf", vf])
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "26",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-shortest",
            ]
        )
        if extra_video_args:
            cmd.extend(extra_video_args)
        cmd.append(str(out_path))

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for frame in frame_generator:
                try:
                    proc.stdin.write(frame.tobytes())
                except BrokenPipeError:
                    break
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
            stderr_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
            code = proc.wait()
            if code != 0:
                raise RuntimeError(f"FFmpeg fixture generation failed ({out_path.name}): {stderr_out}")
    return out_path


def _draw_textured_scene(
    width: int,
    height: int,
    palette_idx: int,
    ball_x_frac: float,
    shift_x: int = 0,
    shift_y: int = 0,
) -> np.ndarray:
    """Render a crisp geometric scene with distinct scenes, corners, and moving foreground."""
    palettes = [
        ((38, 62, 115), (90, 145, 220)),
        ((42, 110, 75), (120, 210, 150)),
        ((115, 52, 48), (225, 130, 110)),
        ((95, 58, 125), (195, 135, 235)),
        ((45, 95, 118), (110, 200, 225)),
    ]
    bg, fg = palettes[palette_idx % len(palettes)]
    frame = np.full((height, width, 3), bg, dtype=np.uint8)

    # Grid of high-contrast feature boxes (gives Lucas-Kanade crisp corners)
    step = width // 6
    for gy in range(height // 6, height - height // 6, step):
        for gx in range(step // 2, width - step // 2, step):
            x0 = gx + shift_x
            y0 = gy + shift_y
            cv2.rectangle(frame, (x0, y0), (x0 + step // 3, y0 + step // 3), fg, 3)

    # Moving foreground disc inside safe middle area
    cx = int(width * ball_x_frac) + shift_x
    cy = int(height * 0.36) + shift_y
    cv2.circle(frame, (cx, cy), width // 11, (240, 240, 240), -1)
    cv2.circle(frame, (cx, cy), width // 11, (20, 20, 20), 4)
    return frame


def _draw_banner_text(
    frame: np.ndarray,
    text: str,
    y_norm: float,
    font_scale: float = 2.4,
    thickness: int = 6,
) -> None:
    """Render bold high-contrast caption banner with dark box backing (CapCut style)."""
    h, w = frame.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, th), baseline = cv2.getTextSize(text, font, font_scale, thickness)
    x = max(24, (w - tw) // 2)
    y = int(h * y_norm)
    pad = 22
    cv2.rectangle(
        frame,
        (max(0, x - pad), max(0, y - th - pad)),
        (min(w - 1, x + tw + pad), min(h - 1, y + baseline + pad)),
        (250, 250, 250),
        -1,
    )
    cv2.putText(frame, text, (x, y), font, font_scale, (15, 15, 15), thickness, cv2.LINE_AA)


def generate_all_fixtures(output_dir: Path = FIXTURES_DIR, force: bool = False) -> dict[str, Path]:
    """Generate all 5 Phase-1 defect fixtures + 30s latency/RAM benchmark fixture."""
    configure_low_ram_threads()
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # ------------------------------------------------------------------
    # Fixture 1: Clean CapCut 15s 1080x1920 30fps CFR Rec.709 -14 LUFS
    # ------------------------------------------------------------------
    p1 = output_dir / "fixture_clean_capcut.mp4"
    if force or not p1.is_file():
        dur, fps = 15.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.185)  # ~ -14.2 LUFS, peak ~ -4.5 dBTP
        # Generate at 540x960 and scale to 1080x1920 in FFmpeg for 4x faster encoding on Celeron
        def _gen1():
            for i in range(int(dur * fps)):
                t = i / float(fps)
                scene_idx = int(t // 3.0)
                ball_x = 0.25 + 0.50 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.45 * t))
                frm = _draw_textured_scene(540, 960, scene_idx, ball_x)
                _draw_banner_text(frm, "CLEAN HOOK TEST", y_norm=0.55, font_scale=1.2, thickness=3)
                yield frm

        _encode_frames_with_audio(
            p1,
            wav,
            _gen1(),
            width=540,
            height=960,
            fps=fps,
            vf="scale=1080:1920:flags=fast_bilinear",
            extra_video_args=[
                "-color_primaries", "bt709",
                "-color_trc", "bt709",
                "-colorspace", "bt709",
            ],
        )
    paths["clean"] = p1

    # ------------------------------------------------------------------
    # Fixture 2: CapCut Smart HDR (bt2020 + arib-std-b67) + VFR drift
    # ------------------------------------------------------------------
    p2 = output_dir / "fixture_smart_hdr_vfr.mp4"
    if force or not p2.is_file():
        dur, fps = 8.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.185)

        def _gen2():
            for i in range(int(dur * fps)):
                t = i / float(fps)
                frm = _draw_textured_scene(540, 960, int(t // 2.5), 0.5)
                yield frm

        _encode_frames_with_audio(
            p2,
            wav,
            _gen2(),
            width=540,
            height=960,
            fps=fps,
            # Strictly monotonic VFR: drop every 3rd frame keeping original PTS (alternating 33ms / 67ms steps)
            vf="scale=1080:1920:flags=fast_bilinear,select=mod(n\\,3)",
            extra_video_args=[
                "-fps_mode", "vfr",
                "-color_primaries", "bt2020",
                "-color_trc", "arib-std-b67",
                "-colorspace", "bt2020nc",
            ],
        )
    paths["smart_hdr_vfr"] = p2

    # ------------------------------------------------------------------
    # Fixture 3: Quiet (-23 LUFS) + True-Peak Clipped (~0.0 dBTP)
    # ------------------------------------------------------------------
    p3 = output_dir / "fixture_quiet_clipped_audio.mp4"
    if force or not p3.is_file():
        dur, fps = 12.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.065, clip_spikes=True)

        def _gen3():
            for i in range(int(dur * fps)):
                t = i / float(fps)
                frm = _draw_textured_scene(540, 960, int(t // 3.0), 0.5)
                yield frm

        _encode_frames_with_audio(
            p3,
            wav,
            _gen3(),
            width=540,
            height=960,
            fps=fps,
            vf="scale=1080:1920:flags=fast_bilinear",
            extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
        )
    paths["quiet_clipped"] = p3

    # ------------------------------------------------------------------
    # Fixture 4: Bottom-Occluded Caption ("3 SECRETS" @ y=0.906) + 2s CapCut End-Slate
    # ------------------------------------------------------------------
    p4 = output_dir / "fixture_occluded_caption_and_endslate.mp4"
    if force or not p4.is_file():
        dur, fps = 10.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.185)

        def _gen4():
            total = int(dur * fps)
            endslate_start_f = int(8.0 * fps)
            for i in range(total):
                if i < endslate_start_f:
                    t = i / float(fps)
                    frm = _draw_textured_scene(540, 960, int(t // 2.5), 0.5)
                    # Draw burned-in caption at y_norm=0.906 (equivalent to Y=1740 on 1080x1920)
                    _draw_banner_text(frm, "3 SECRETS", y_norm=0.906, font_scale=1.35, thickness=4)
                else:
                    # Dark CapCut default ending slate
                    frm = np.full((960, 540, 3), 8, dtype=np.uint8)
                    cv2.putText(
                        frm,
                        "CapCut",
                        (125, 495),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        2.4,
                        (245, 245, 245),
                        6,
                        cv2.LINE_AA,
                    )
                yield frm

        _encode_frames_with_audio(
            p4,
            wav,
            _gen4(),
            width=540,
            height=960,
            fps=fps,
            vf="scale=1080:1920:flags=fast_bilinear",
            extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
        )
    paths["occluded_endslate"] = p4

    # ------------------------------------------------------------------
    # Fixture 5: 0.55s Leading Dead-Air + Synthetic High-Frequency Camera Shake
    # ------------------------------------------------------------------
    p5 = output_dir / "fixture_intro_dead_air_and_shake.mp4"
    if force or not p5.is_file():
        dur, fps = 10.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.185, leading_silence_sec=0.55)

        # Pure static textured canvas translated globally by high-frequency handheld jitter
        # (ensures zero independent foreground motion vs strong global camera shake!)
        base_canvas = np.full((1120, 700, 3), (45, 72, 105), dtype=np.uint8)
        for gy in range(100, 1020, 95):
            for gx in range(90, 610, 95):
                cv2.rectangle(base_canvas, (gx, gy), (gx + 42, gy + 42), (225, 225, 225), -1)
                cv2.rectangle(base_canvas, (gx + 10, gy + 10), (gx + 32, gy + 32), (25, 40, 65), 3)

        def _gen5():
            for i in range(int(dur * fps)):
                t = i / float(fps)
                # 8 Hz + 4.3 Hz handheld tremor -> reverses sign every 10fps step!
                dx = int(round(26.0 * math.sin(2.0 * math.pi * 8.0 * t) + 18.0 * math.cos(2.0 * math.pi * 4.3 * t)))
                dy = int(round(22.0 * math.cos(2.0 * math.pi * 8.0 * t) + 14.0 * math.sin(2.0 * math.pi * 4.7 * t)))
                ox = 80 + dx
                oy = 80 + dy
                yield base_canvas[oy : oy + 960, ox : ox + 540]

        _encode_frames_with_audio(
            p5,
            wav,
            _gen5(),
            width=540,
            height=960,
            fps=fps,
            vf="scale=1080:1920:flags=fast_bilinear",
            extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
        )
    paths["dead_air_shake"] = p5

    # ------------------------------------------------------------------
    # Fixture 6: 30s 1080p30 Hardware Budget Gate Benchmark Clip
    # ------------------------------------------------------------------
    p6 = output_dir / "fixture_bench_30s.mp4"
    if force or not p6.is_file():
        dur, fps = 30.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.185)

        def _gen6():
            for i in range(int(dur * fps)):
                t = i / float(fps)
                scene_idx = int(t // 4.0)
                ball_x = 0.25 + 0.50 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.4 * t))
                frm = _draw_textured_scene(540, 960, scene_idx, ball_x)
                _draw_banner_text(frm, f"STEP {scene_idx + 1} CAPCUT", y_norm=0.52, font_scale=1.15, thickness=3)
                yield frm

        _encode_frames_with_audio(
            p6,
            wav,
            _gen6(),
            width=540,
            height=960,
            fps=fps,
            vf="scale=1080:1920:flags=fast_bilinear",
            extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
        )
    paths["bench_30s"] = p6

    return paths


if __name__ == "__main__":
    generated = generate_all_fixtures()
    for name, path in generated.items():
        print(f"Generated {name:18s} -> {path} ({path.stat().st_size / 1024:.1f} KB)")
