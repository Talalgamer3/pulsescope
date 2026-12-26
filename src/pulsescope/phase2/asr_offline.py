"""Stage 3A: 100% Offline, VAD-Gated, subprocess-isolated Word-Timestamped ASR.

Engine Priority:
  0. Fast acoustic VAD pre-gate (<0.08s): skips dictation completely on silent/music-only B-roll
     so background noise never wastes 50s hallucinating random words.
  1. Portable SSE4.2-safe `whisper-cli` (`whisper.cpp` + `models/ggml-tiny*.bin`) when present.
  2. Built-in Microsoft-signed Windows SAPI5 offline dictation (`scripts/sapi5_asr_worker.ps1`)
     with auto-selected culture (`en-US`, `fr-FR`, etc.) and strict timeout/confidence guards.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from pulsescope.config import BIN_DIR, DEFAULT_THREADS, MODELS_DIR, PROJECT_ROOT
from pulsescope.phase2.prosody_analyzer import _extract_f0_series
from pulsescope.schemas.phase1_models import InputMeta
from pulsescope.schemas.phase2_models import ASRReport, WordToken

DEFAULT_WHISPER_MODEL = MODELS_DIR / "ggml-tiny.en-q5_1.bin"
SAPI5_WORKER_SCRIPT = PROJECT_ROOT / "scripts" / "sapi5_asr_worker.ps1"

_RE_PUNCT_ONLY = re.compile(r"^[\W_]+$", re.UNICODE)
_RE_WHISPER_SPECIAL = re.compile(r"^\[.*\]$")
_RE_ARABIC = re.compile(r"[\u0600-\u06FF]")
_RE_FRENCH_ACCENTS = re.compile(r"[éèêëàâçîïôùûüœæ]", re.IGNORECASE)
_RE_FRENCH_WORDS = re.compile(
    r"\b(bonjour|salut|pourquoi|avec|dans|vous|nous|c'est|très|voici|jamais|toujours|faites|vidéo|votre|notre|être)\b",
    re.IGNORECASE,
)
_RE_SPANISH_MARKERS = re.compile(
    r"[ñ¡¿áíóú]|\b(hola|porque|cómo|pero|nunca|siempre|estás|también|aquí)\b",
    re.IGNORECASE,
)
_RE_ENGLISH_COMMON = re.compile(
    r"\b(the|and|for|with|this|that|your|from|watch|follow|thanks|guys|welcome|back)\b",
    re.IGNORECASE,
)
_WHISPER_CLI_CACHE: dict[str, Path | None] = {}


def detect_text_language_hint(text: str) -> str:
    """Detect script/language hint (`ar`, `fr`, `es`, `en`) from OCR or transcript text."""
    if not text or not text.strip():
        return "en"
    if len(_RE_ARABIC.findall(text)) >= 2:
        return "ar"
    en_hits = len(_RE_ENGLISH_COMMON.findall(text))
    fr_hits = len(_RE_FRENCH_ACCENTS.findall(text)) + len(_RE_FRENCH_WORDS.findall(text)) * 2
    es_hits = len(_RE_SPANISH_MARKERS.findall(text)) * 2
    if fr_hits >= 3 and fr_hits >= es_hits and fr_hits > en_hits:
        return "fr"
    if es_hits >= 3 and es_hits > en_hits:
        return "es"
    return "en"


def run_acoustic_vad_pregate(wav_path: Path) -> tuple[bool, float, float, float]:
    """Fast (<80ms) speech-presence VAD pre-gate before invoking ASR.

    Returns `(likely_speech, voiced_frame_ratio, speech_mod_cv, speech_band_snr_db)`.
    Rejects silent tracks, flat music beds, and heavy-bass B-roll drones cleanly.
    """
    try:
        sr, data = wavfile.read(str(wav_path))
    except Exception:
        return False, 0.0, 0.0, -30.0
    if data.size < sr // 4:
        return False, 0.0, 0.0, -30.0

    samples = data.astype(np.float32) / 32768.0
    if samples.ndim > 1:
        samples = samples.mean(axis=1)

    nyq = 0.5 * sr
    sos_sp = butter(4, [180.0 / nyq, min(3600.0, nyq - 200.0) / nyq], btype="bandpass", output="sos")
    sos_lo = butter(4, [40.0 / nyq, 145.0 / nyq], btype="bandpass", output="sos")
    sos_hi = butter(4, [4500.0 / nyq, min(7800.0, nyq - 100.0) / nyq], btype="bandpass", output="sos")

    sp = sosfilt(sos_sp, samples)
    lo = sosfilt(sos_lo, samples)
    hi = sosfilt(sos_hi, samples)

    win = max(1, int(sr * 0.025))  # 25ms speech envelope bins
    n_win = sp.size // win
    if n_win < 8:
        return False, 0.0, 0.0, -30.0

    sp_frames = sp[: n_win * win].reshape(n_win, win)
    env = np.sqrt(np.mean(sp_frames * sp_frames, axis=1) + 1e-12)
    env_db = 20.0 * np.log10(env)

    active_ratio = float(np.mean(env_db > -42.0))
    if active_ratio < 0.08:
        return False, 0.0, 0.0, -30.0

    mod_cv = float(np.std(env) / (float(np.mean(env)) + 1e-9))

    # Syllabic 2-8 Hz envelope rhythm ratio
    env_hp = env - float(np.mean(env))
    spec_env = np.abs(np.fft.rfft(env_hp))
    freqs = np.fft.rfftfreq(env_hp.size, d=0.025)
    denom = float(np.sum(spec_env[freqs >= 0.5] ** 2)) + 1e-12
    syl_ratio = float(np.sum(spec_env[(freqs >= 2.0) & (freqs <= 8.0)] ** 2)) / denom

    sp_pow = float(np.mean(sp * sp))
    oob_pow = float(np.mean(lo * lo)) + float(np.mean(hi * hi))
    snr_db = float(10.0 * np.log10((sp_pow + 1e-12) / (oob_pow + 1e-12)))

    # Pure flat music/car drone check before pitch tracking
    if mod_cv < 0.16:
        return False, 0.0, round(mod_cv, 3), round(snr_db, 2)
    if snr_db < -5.0 and syl_ratio < 0.28:
        return False, 0.0, round(mod_cv, 3), round(snr_db, 2)

    _, _, voiced_ratio = _extract_f0_series(wav_path)

    # Require genuine voiced pitch presence AND syllabic speech envelope modulation
    likely_speech = (
        voiced_ratio >= 0.15
        and mod_cv >= 0.18
        and syl_ratio >= 0.18
        and snr_db >= -6.0
    )
    return likely_speech, voiced_ratio, round(mod_cv, 3), round(snr_db, 2)


def _probe_whisper_cli() -> Path | None:
    """Return usable whisper-cli binary if present and permitted by CPU ISA + OS policy."""
    if "path" in _WHISPER_CLI_CACHE:
        return _WHISPER_CLI_CACHE["path"]

    exe = "whisper-cli.exe" if sys.platform == "win32" else "whisper-cli"
    candidates = [BIN_DIR / exe]
    on_path = shutil.which("whisper-cli")
    if on_path:
        candidates.append(Path(on_path))

    for cand in candidates:
        if not cand.is_file():
            continue
        try:
            res = subprocess.run(
                [str(cand), "--help"],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            if res.returncode == 0:
                _WHISPER_CLI_CACHE["path"] = cand
                return cand
        except OSError:
            continue

    _WHISPER_CLI_CACHE["path"] = None
    return None


def _run_whisper_cli_subprocess(
    cli_path: Path,
    model_path: Path,
    wav_path: Path,
) -> tuple[str, str, list[WordToken]]:
    """Invoke whisper-cli (-ojf -ml 1 -sow -t 2 -np) and parse word-level JSON."""
    with tempfile.TemporaryDirectory(prefix="ps_wcpp_") as tmp_dir:
        out_prefix = Path(tmp_dir) / "asr_out"
        cmd = [
            str(cli_path),
            "-m",
            str(model_path),
            "-f",
            str(wav_path),
            "-ojf",
            "-ml",
            "1",
            "-sow",
            "-t",
            str(DEFAULT_THREADS),
            "-np",
            "-of",
            str(out_prefix),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120.0, check=False)
        json_file = Path(f"{out_prefix}.json")
        if res.returncode != 0 or not json_file.is_file():
            raise RuntimeError(f"whisper-cli failed ({res.returncode}): {res.stderr.strip()}")

        payload = json.loads(json_file.read_text(encoding="utf-8", errors="ignore"))
        lang = str((payload.get("result") or {}).get("language") or "en")[:2].lower()
        words: list[WordToken] = []
        for seg in payload.get("transcription") or []:
            toks = seg.get("tokens") or []
            if toks:
                cur_word = ""
                cur_start: float | None = None
                cur_end = 0.0
                cur_probs: list[float] = []

                def _flush() -> None:
                    nonlocal cur_word, cur_start, cur_end, cur_probs
                    cleaned = cur_word.strip()
                    if cleaned and not _RE_PUNCT_ONLY.match(cleaned) and cur_start is not None:
                        words.append(
                            WordToken(
                                word=cleaned,
                                start_sec=round(max(0.0, cur_start), 3),
                                end_sec=round(max(cur_start, cur_end), 3),
                                confidence=round(sum(cur_probs) / max(1, len(cur_probs)), 3),
                            )
                        )
                    cur_word = ""
                    cur_start = None
                    cur_end = 0.0
                    cur_probs = []

                for tk in toks:
                    txt = str(tk.get("text") or "")
                    if not txt or _RE_WHISPER_SPECIAL.match(txt.strip()):
                        continue
                    offsets = tk.get("offsets") or {}
                    t0 = float(offsets.get("from", 0)) / 1000.0
                    t1 = float(offsets.get("to", offsets.get("from", 0))) / 1000.0
                    prob = float(tk.get("p", 0.9))
                    if txt.startswith(" "):
                        _flush()
                        cur_word = txt.lstrip()
                        cur_start = t0
                        cur_end = t1
                        cur_probs = [prob]
                    else:
                        if cur_start is None:
                            cur_start = t0
                        cur_word += txt
                        cur_end = max(cur_end, t1)
                        cur_probs.append(prob)
                _flush()
            else:
                text = str(seg.get("text") or "").strip()
                offsets = seg.get("offsets") or {}
                s0 = float(offsets.get("from", 0)) / 1000.0
                s1 = float(offsets.get("to", s0 * 1000.0 + 300.0)) / 1000.0
                parts = [p for p in text.split() if not _RE_PUNCT_ONLY.match(p)]
                if parts:
                    dt = max(0.05, s1 - s0) / len(parts)
                    for idx, p in enumerate(parts):
                        words.append(
                            WordToken(
                                word=p,
                                start_sec=round(s0 + idx * dt, 3),
                                end_sec=round(s0 + (idx + 1) * dt, 3),
                                confidence=0.85,
                            )
                        )
        return f"whisper_cpp:{model_path.name}", lang, words


def _run_windows_sapi5_subprocess(
    wav_path: Path,
    culture: str = "auto",
    min_confidence: float = 0.42,
) -> tuple[str, str, list[WordToken]]:
    """Run Microsoft-signed offline SAPI5 dictation in an isolated PowerShell subprocess safely."""
    if sys.platform != "win32" or not SAPI5_WORKER_SCRIPT.is_file():
        return "none", "none", []

    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SAPI5_WORKER_SCRIPT),
        "-WavPath",
        str(wav_path),
        "-Culture",
        culture,
        "-MinConfidence",
        f"{min_confidence:.2f}",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60.0, check=False)
    except subprocess.TimeoutExpired:
        return "windows_sapi5_offline:timeout", "none", []
    except OSError:
        return "windows_sapi5_offline:os_error", "none", []

    if res.returncode != 0 or not res.stdout.strip():
        return "windows_sapi5_offline:error", "none", []

    raw_lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip().startswith("{")]
    if not raw_lines:
        return "windows_sapi5_offline:empty", "none", []
    try:
        data = json.loads(raw_lines[-1])
    except json.JSONDecodeError:
        return "windows_sapi5_offline:parse_error", "none", []

    engine = str(data.get("engine") or "windows_sapi5_offline")
    cul = str(data.get("culture") or "en-US")
    lang_code = cul[:2].lower() if len(cul) >= 2 and cul != "none" else "en"

    words: list[WordToken] = []
    for item in data.get("words") or []:
        wtxt = str(item.get("word") or "").strip()
        if not wtxt or _RE_PUNCT_ONLY.match(wtxt):
            continue
        s0 = max(0.0, float(item.get("start_sec", 0.0)))
        s1 = max(s0, float(item.get("end_sec", s0)))
        conf = max(0.0, min(1.0, float(item.get("confidence", 0.5))))
        words.append(
            WordToken(
                word=wtxt,
                start_sec=round(s0, 3),
                end_sec=round(s1, 3),
                confidence=round(conf, 3),
            )
        )
    return engine, lang_code, words


def _merge_word_coverage_sec(words: list[WordToken], duration_sec: float) -> float:
    """Compute non-overlapping total voiced word coverage in seconds."""
    if not words:
        return 0.0
    spans = sorted((w.start_sec, max(w.start_sec + 0.05, w.end_sec)) for w in words)
    merged: list[tuple[float, float]] = [spans[0]]
    for s, e in spans[1:]:
        ps, pe = merged[-1]
        if s <= pe + 0.15:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    total = sum(max(0.0, min(duration_sec, e) - max(0.0, s)) for s, e in merged)
    return min(duration_sec, total)


def run_offline_asr(
    wav_path: Path | None,
    meta: InputMeta,
    model_path: Path = DEFAULT_WHISPER_MODEL,
    ocr_hint_text: str = "",
) -> ASRReport:
    """Execute VAD-gated, 100% offline subprocess ASR with graceful non-speech & multilingual routing."""
    if wav_path is None or not wav_path.is_file():
        return ASRReport(
            engine="none",
            is_speech_driven=False,
            detected_language="none",
            word_count=0,
            speech_coverage_ratio=0.0,
            mean_wpm=0.0,
            speech_onset_sec=None,
            transcript_text="",
            words=[],
        )

    # 1. Fast acoustic VAD pre-gate (<80ms): skips music-only / silent B-roll cleanly
    likely_speech, voiced_ratio, _, _ = run_acoustic_vad_pregate(wav_path)
    if not likely_speech:
        return ASRReport(
            engine="vad_skipped:non_speech",
            is_speech_driven=False,
            detected_language=detect_text_language_hint(ocr_hint_text) if ocr_hint_text.strip() else "none",
            word_count=0,
            speech_coverage_ratio=0.0,
            mean_wpm=0.0,
            speech_onset_sec=None,
            transcript_text="",
            words=[],
        )

    ocr_lang_hint = detect_text_language_hint(ocr_hint_text)
    sapi_culture = {"fr": "fr-FR", "en": "en-US", "es": "es-ES"}.get(ocr_lang_hint, "auto")

    engine = "none"
    detected_lang = ocr_lang_hint
    words: list[WordToken] = []

    cli = _probe_whisper_cli()
    if cli is not None and model_path.is_file():
        try:
            engine, detected_lang, words = _run_whisper_cli_subprocess(cli, model_path, wav_path)
        except Exception:
            engine, detected_lang, words = _run_windows_sapi5_subprocess(
                wav_path, culture=sapi_culture, min_confidence=0.42
            )
    else:
        # Skip English SAPI5 hallucination when on-screen captions are Arabic (SAPI5 lacks ar-SA dictation)
        if ocr_lang_hint == "ar":
            engine, detected_lang, words = "vad_non_latin_speech:ar", "ar", []
        else:
            engine, detected_lang, words = _run_windows_sapi5_subprocess(
                wav_path, culture=sapi_culture, min_confidence=0.42
            )

    # Clamp timestamps to video duration
    clamped: list[WordToken] = []
    for w in words:
        s0 = min(meta.duration_sec, max(0.0, w.start_sec))
        s1 = min(meta.duration_sec, max(s0, w.end_sec))
        clamped.append(
            WordToken(word=w.word, start_sec=round(s0, 3), end_sec=round(s1, 3), confidence=w.confidence)
        )

    word_count = len(clamped)
    cov_sec = _merge_word_coverage_sec(clamped, meta.duration_sec)
    cov_ratio = round(min(1.0, cov_sec / max(meta.duration_sec, 0.1)), 3)

    # Require >= 5 words, >= 12% temporal coverage, AND acoustic voiced ratio >= 0.15
    is_speech_driven = (word_count >= 5) and (cov_ratio >= 0.12) and (voiced_ratio >= 0.15)
    if not is_speech_driven:
        # Discard stray 1-4 word background noise hallucinations completely
        clamped = []
        word_count = 0
        cov_ratio = 0.0

    mean_wpm = round((word_count / max(cov_sec, 1.0)) * 60.0, 1) if is_speech_driven else 0.0
    speech_onset = clamped[0].start_sec if (is_speech_driven and clamped) else None
    transcript = " ".join(w.word for w in clamped)

    if transcript:
        text_lang = detect_text_language_hint(f"{transcript} {ocr_hint_text}")
        if text_lang != "en":
            detected_lang = text_lang
    elif ocr_lang_hint != "en":
        detected_lang = ocr_lang_hint
    elif not is_speech_driven:
        detected_lang = "none"

    return ASRReport(
        engine=engine,
        is_speech_driven=is_speech_driven,
        detected_language=detected_lang,
        word_count=word_count,
        speech_coverage_ratio=cov_ratio,
        mean_wpm=mean_wpm,
        speech_onset_sec=speech_onset,
        transcript_text=transcript,
        words=clamped,
    )
