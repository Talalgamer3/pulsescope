"""Synthesize 100% offline adversarial SAPI5 speech + video corpus for Day-6 CI gate."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from scipy.io import wavfile

from pulsescope.config import DEFAULT_THREADS, PROJECT_ROOT, configure_low_ram_threads
from pulsescope.utils.ffmpeg_runner import resolve_binary
from scripts.generate_phase1_fixtures import (
    _draw_banner_text,
    _draw_textured_scene,
    _encode_frames_with_audio,
    _make_speech_band_audio,
)

MINI_CORPUS_DIR = PROJECT_ROOT / "tests" / "fixtures_phase2_corpus"


def synthesize_sapi5_wav(
    ssml_or_text: str,
    target_rms: float = 0.185,
    leading_silence_sec: float = 0.0,
    is_ssml: bool = True,
    voice_name: str = "Microsoft Zira Desktop",
) -> tuple[np.ndarray, float]:
    """Generate 16 kHz mono 16-bit PCM speech offline via Windows SAPI5."""
    ffmpeg = resolve_binary("ffmpeg")
    with tempfile.TemporaryDirectory(prefix="ps_sapi_") as tmp:
        raw_wav = Path(tmp) / "raw.wav"
        pcm_wav = Path(tmp) / "pcm16k.wav"
        txt_file = Path(tmp) / "script.txt"
        txt_file.write_text(ssml_or_text, encoding="utf-8")

        speak_method = "SpeakSsml" if is_ssml else "Speak"
        ps_code = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"try {{ $s.SelectVoice('{voice_name}') }} catch {{}}; "
            f"$s.SetOutputToWaveFile('{str(raw_wav)}'); "
            f"$content = Get-Content -Raw -Encoding UTF8 '{str(txt_file)}'; "
            f"$s.{speak_method}($content); "
            "$s.Dispose();"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_code],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or not raw_wav.is_file():
            raise RuntimeError(f"SAPI5 synthesis failed: {res.stderr.strip()}")

        # Convert to 16 kHz mono PCM and trim trailing silence slightly
        subprocess.run(
            [
                str(ffmpeg),
                "-y",
                "-nostdin",
                "-threads",
                str(DEFAULT_THREADS),
                "-v",
                "error",
                "-i",
                str(raw_wav),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-acodec",
                "pcm_s16le",
                str(pcm_wav),
            ],
            check=True,
            capture_output=True,
        )
        sr, data = wavfile.read(str(pcm_wav))
        sig = data.astype(np.float32) / 32768.0
        if sig.ndim > 1:
            sig = sig.mean(axis=1)

        # Strip tiny leading SAPI5 silence pad so winner starts crisply at 0.0s
        nz = np.flatnonzero(np.abs(sig) > 0.015)
        if nz.size > 0:
            lead = max(0, int(nz[0]) - int(0.02 * sr))
            tail = min(sig.size, int(nz[-1]) + int(0.08 * sr))
            sig = sig[lead:tail]

        # Normalize to target RMS (~ -14 LUFS) with safe -2.0 dBTP headroom
        rms = float(np.sqrt(np.mean(sig * sig) + 1e-12))
        if rms > 1e-6:
            sig = sig * (target_rms / rms)
        peak = float(np.max(np.abs(sig)))
        if peak > 0.78:
            sig = sig * (0.78 / peak)

        if leading_silence_sec > 0.0:
            pad = np.zeros(int(round(leading_silence_sec * sr)), dtype=np.float32)
            sig = np.concatenate([pad, sig])

        pcm_out = (np.clip(sig, -0.95, 0.95) * 32767.0).astype(np.int16)
        return pcm_out, pcm_out.size / float(sr)


def _generate_calm_talking_head(
    out_path: Path,
    ssml: str,
    safe_headline: str,
) -> Path:
    """Create a locked-tripod, zero-cut calm storyteller video with expressive SSML speech."""
    wav, dur = synthesize_sapi5_wav(ssml, target_rms=0.185, leading_silence_sec=0.0, is_ssml=True)
    fps = 30
    total_frames = max(fps * 4, int(math.ceil(dur * fps)))

    # Calm static studio frame (zero cuts, zero camera shake, clear safe-zone headline in 0..3s)
    static_base = np.full((960, 540, 3), (42, 54, 72), dtype=np.uint8)
    # Soft studio silhouette / desk background
    cv2.ellipse(static_base, (270, 390), (85, 110), 0, 0, 360, (175, 195, 220), -1)
    cv2.ellipse(static_base, (270, 620), (165, 145), 0, 0, 360, (75, 95, 125), -1)
    with_hook = static_base.copy()
    _draw_banner_text(with_hook, safe_headline, y_norm=0.22, font_scale=0.95, thickness=3)

    def _gen():
        hook_end = int(3.0 * fps)
        for i in range(total_frames):
            yield with_hook if i < hook_end else static_base

    return _encode_frames_with_audio(
        out_path,
        wav,
        _gen(),
        width=540,
        height=960,
        fps=fps,
        vf="scale=1080:1920:flags=fast_bilinear",
        extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
    )


def _generate_shaky_vacuum_flop(
    out_path: Path,
    ssml: str,
    mismatched_wall_text: str,
    leading_silence_sec: float = 0.55,
) -> Path:
    """Create a fast-cut, shaky, throat-clearing semantic-vacuum flop with dense mismatched text."""
    wav, dur = synthesize_sapi5_wav(
        ssml,
        target_rms=0.185,
        leading_silence_sec=leading_silence_sec,
        is_ssml=True,
    )
    fps = 30
    total_frames = max(fps * 4, int(math.ceil(dur * fps)))

    # Textured canvases for rapid cuts + high-frequency 8 Hz camera shake
    canvases = []
    bg_colors = [(45, 72, 105), (95, 45, 55), (42, 95, 65), (90, 55, 115)]
    for bg in bg_colors:
        c = np.full((1120, 700, 3), bg, dtype=np.uint8)
        for gy in range(100, 1020, 95):
            for gx in range(90, 610, 95):
                cv2.rectangle(c, (gx, gy), (gx + 42, gy + 42), (225, 225, 225), -1)
                cv2.rectangle(c, (gx + 10, gy + 10), (gx + 32, gy + 32), (20, 30, 50), 3)
        canvases.append(c)

    def _gen():
        for i in range(total_frames):
            t = i / float(fps)
            # Rapid chaotic cuts every 0.8s (75 CPM!) + 8 Hz handheld jitter
            scene_idx = int(t / 0.8) % len(canvases)
            dx = int(round(26.0 * math.sin(2.0 * math.pi * 8.0 * t) + 18.0 * math.cos(2.0 * math.pi * 4.3 * t)))
            dy = int(round(22.0 * math.cos(2.0 * math.pi * 8.0 * t) + 14.0 * math.sin(2.0 * math.pi * 4.7 * t)))
            ox, oy = 80 + dx, 80 + dy
            frm = canvases[scene_idx][oy : oy + 960, ox : ox + 540].copy()
            # Unrelated 10-word CapCut wall of text split across two lines in mid-frame
            _draw_banner_text(frm, mismatched_wall_text[:34], y_norm=0.48, font_scale=0.68, thickness=2)
            _draw_banner_text(frm, mismatched_wall_text[34:], y_norm=0.56, font_scale=0.68, thickness=2)
            yield frm

    return _encode_frames_with_audio(
        out_path,
        wav,
        _gen(),
        width=540,
        height=960,
        fps=fps,
        vf="scale=1080:1920:flags=fast_bilinear",
        extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
    )


def generate_adversarial_mini_corpus(
    output_dir: Path = MINI_CORPUS_DIR,
    force: bool = False,
) -> Path:
    """Build 6-video offline adversarial corpus + manifest.json and return manifest path."""
    configure_low_ram_threads()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"

    # Bucket A — Winner 1: Calm expressive talking-head CapCut HDR tutorial
    w1 = output_dir / "winner_calm_capcut_hdr.mp4"
    if force or not w1.is_file():
        ssml_w1 = (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
            '<prosody pitch="+22%" rate="+6%">Stop using CapCut Smart HDR on Instagram Reels!</prosody> '
            '<prosody pitch="-12%" rate="+4%">Here are 3 export settings that double sharpness in 1080p.</prosody> '
            '<prosody pitch="+18%" rate="+8%">First, switch your color space to Rec 709.</prosody> '
            '<prosody pitch="-15%" rate="+4%">But here is the real catch:</prosody> '
            '<prosody pitch="+24%" rate="+6%">turning loudness normalization on prevents clipping distortion. '
            "Save this checklist before your next export!</prosody>"
            "</speak>"
        )
        _generate_calm_talking_head(w1, ssml_w1, "CAPCUT 1080P EXPORT FIX")

    # Bucket A — Winner 2: Calm expressive talking-head YouTube Shorts audio hook
    w2 = output_dir / "winner_calm_shorts_audio.mp4"
    if force or not w2.is_file():
        ssml_w2 = (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
            '<prosody pitch="+25%" rate="+6%">Why do your YouTube Shorts stall at 200 views?</prosody> '
            '<prosody pitch="-14%" rate="+4%">After testing 50 edits, 1 audio mistake ruins retention.</prosody> '
            '<prosody pitch="+16%" rate="+6%">Instead, drop background music to minus 18 decibels</prosody> '
            '<prosody pitch="-10%" rate="+6%">and boost voice clarity to 35 percent. '
            "Share this audio rule with every editor!</prosody>"
            "</speak>"
        )
        _generate_calm_talking_head(w2, ssml_w2, "WHY SHORTS STALL AT 200")

    # Bucket B — Flop 1: Shaky, throat-clearing, semantic vacuum, mismatched wall-of-text, outro bleed
    f1 = output_dir / "flop_shaky_throat_clearing.mp4"
    if force or not f1.is_file():
        ssml_f1 = (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
            '<prosody pitch="0%" rate="-10%">Hey guys welcome back. Wait till the end bro, '
            "this is literally so crazy and wild. I just wanted to talk about things today. "
            "Thanks for watching, follow for more, comment below, link in bio, see you in the next video.</prosody>"
            "</speak>"
        )
        _generate_shaky_vacuum_flop(
            f1,
            ssml_f1,
            "WAIT TILL THE END GUYS CRAZY WILD STUFF REALLY AMAZING RIGHT NOW",
            leading_silence_sec=0.55,
        )

    # Bucket B — Flop 2: Hyper-cut shaky semantic vacuum + outro CTA bleed
    f2 = output_dir / "flop_fast_cut_vacuum.mp4"
    if force or not f2.is_file():
        ssml_f2 = (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
            '<prosody pitch="0%" rate="-8%">Hello everyone, watch this right now, nobody is ready '
            "for what happens, literally amazing stuff. Hope this helped, like and subscribe, "
            "don't forget to follow for more, that's it for today.</prosody>"
            "</speak>"
        )
        _generate_shaky_vacuum_flop(
            f2,
            ssml_f2,
            "NOBODY IS READY FOR THIS PART TWO WATCH ALL THE WAY TO THE END",
            leading_silence_sec=0.45,
        )

    # Bucket C — Sabotaged Twin 1: Smart HDR + VFR + CapCut End-Slate
    c1 = output_dir / "sabotaged_hdr_vfr_endslate.mp4"
    if force or not c1.is_file():
        dur, fps = 9.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.185)

        def _genc1():
            total = int(dur * fps)
            es = int(7.0 * fps)
            for i in range(total):
                if i < es:
                    yield _draw_textured_scene(540, 960, int(i // 90), 0.5)
                else:
                    frm = np.full((960, 540, 3), 8, dtype=np.uint8)
                    cv2.putText(frm, "CapCut", (125, 495), cv2.FONT_HERSHEY_SIMPLEX, 2.4, (245, 245, 245), 6, cv2.LINE_AA)
                    yield frm

        _encode_frames_with_audio(
            c1,
            wav,
            _genc1(),
            width=540,
            height=960,
            fps=fps,
            vf="scale=1080:1920:flags=fast_bilinear,select=mod(n\\,3)",
            extra_video_args=[
                "-fps_mode", "vfr",
                "-color_primaries", "bt2020",
                "-color_trc", "arib-std-b67",
                "-colorspace", "bt2020nc",
            ],
        )

    # Bucket C — Sabotaged Twin 2: Occluded bottom caption + quiet audio + intro dead air
    c2 = output_dir / "sabotaged_occluded_quiet_deadair.mp4"
    if force or not c2.is_file():
        dur, fps = 9.0, 30
        wav = _make_speech_band_audio(dur, target_rms=0.060, leading_silence_sec=0.55)

        def _genc2():
            for i in range(int(dur * fps)):
                frm = _draw_textured_scene(540, 960, int(i // 90), 0.5)
                _draw_banner_text(frm, "3 SECRETS", y_norm=0.906, font_scale=1.35, thickness=4)
                yield frm

        _encode_frames_with_audio(
            c2,
            wav,
            _genc2(),
            width=540,
            height=960,
            fps=fps,
            vf="scale=1080:1920:flags=fast_bilinear",
            extra_video_args=["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"],
        )

    manifest = [
        {
            "file": w1.name,
            "bucket": "A_WINNER",
            "is_calm_talking_head": True,
            "actual_apv_pct": 88.0,
            "injected_defects": [],
        },
        {
            "file": w2.name,
            "bucket": "A_WINNER",
            "is_calm_talking_head": True,
            "actual_apv_pct": 84.0,
            "injected_defects": [],
        },
        {
            "file": f1.name,
            "bucket": "B_FLOP",
            "is_calm_talking_head": False,
            "actual_apv_pct": 22.0,
            "injected_defects": [],
        },
        {
            "file": f2.name,
            "bucket": "B_FLOP",
            "is_calm_talking_head": False,
            "actual_apv_pct": 28.0,
            "injected_defects": [],
        },
        {
            "file": c1.name,
            "bucket": "C_SABOTAGED",
            "is_calm_talking_head": False,
            "actual_apv_pct": None,
            "injected_defects": [
                "CAPCUT_SMART_HDR_TRAP",
                "VARIABLE_FRAMERATE_DRIFT",
                "CAPCUT_END_SLATE_DETECTED",
            ],
        },
        {
            "file": c2.name,
            "bucket": "C_SABOTAGED",
            "is_calm_talking_head": False,
            "actual_apv_pct": None,
            "injected_defects": [
                "SAFEZONE_CAPTION_OCCLUSION",
                "AUDIO_TOO_QUIET",
                "INTRO_DEAD_AIR",
            ],
        },
    ]
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


if __name__ == "__main__":
    mp = generate_adversarial_mini_corpus()
    print(f"Adversarial mini-corpus manifest ready -> {mp}")
