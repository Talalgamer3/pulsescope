"""Verify offline PulseScope runtime, CPU ISA flags, RAM budget, and binaries."""

from __future__ import annotations

import asyncio
import ctypes
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BIN_DIR = PROJECT_ROOT / "bin"
MODELS_DIR = PROJECT_ROOT / "models"
YUNET_PATH = MODELS_DIR / "face_detection_yunet_2023mar.onnx"

BANNED_PACKAGES = [
    "torch",
    "torchvision",
    "torchaudio",
    "paddle",
    "paddleocr",
    "mediapipe",
    "ollama",
    "openai",
    "google.genai",
    "groq",
]


def detect_cpu_isa() -> dict[str, bool]:
    """Query Windows kernel32 IsProcessorFeaturePresent for SSE/AVX flags."""
    if sys.platform != "win32":
        return {"sse2": True, "sse42": True, "avx": False, "avx2": False}
    kernel32 = ctypes.windll.kernel32
    # Official Win32 PF_* constants
    pf_map = {
        "sse2": 10,   # PF_XMMI64_INSTRUCTIONS_AVAILABLE
        "sse3": 13,   # PF_SSE3_INSTRUCTIONS_AVAILABLE
        "sse41": 37,  # PF_SSE4_1_INSTRUCTIONS_AVAILABLE
        "sse42": 38,  # PF_SSE4_2_INSTRUCTIONS_AVAILABLE
        "avx": 39,    # PF_AVX_INSTRUCTIONS_AVAILABLE
        "avx2": 40,   # PF_AVX2_INSTRUCTIONS_AVAILABLE
    }
    return {name: bool(kernel32.IsProcessorFeaturePresent(code)) for name, code in pf_map.items()}


def resolve_binary(name: str) -> Path | None:
    """Resolve binary from project ./bin, system PATH, or WinGet Links."""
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
    return None


def verify_winrt_ocr() -> tuple[bool, str]:
    """Smoke-test Windows native Windows.Media.Ocr on an in-memory image."""
    try:
        import cv2
        import numpy as np
        from winrt.windows.graphics.imaging import (
            BitmapAlphaMode,
            BitmapPixelFormat,
            SoftwareBitmap,
        )
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter
    except Exception as exc:
        return False, f"WinRT OCR unavailable: {exc}"

    async def _run() -> tuple[bool, str]:
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            langs = list(OcrEngine.get_available_recognizer_languages())
            if not langs:
                return False, "No Windows OCR recognizer languages installed"
            engine = OcrEngine.try_create_from_language(langs[0])
        if engine is None:
            return False, "Could not instantiate Windows OcrEngine"

        canvas = np.full((120, 480, 4), 255, dtype=np.uint8)
        cv2.putText(
            canvas,
            "CapCut 3 SECRETS",
            (24, 78),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.4,
            (0, 0, 0, 255),
            3,
            cv2.LINE_AA,
        )
        writer = DataWriter()
        writer.write_bytes(canvas.tobytes())
        ibuf = writer.detach_buffer()
        bmp = SoftwareBitmap.create_copy_from_buffer(
            ibuf, BitmapPixelFormat.BGRA8, 480, 120, BitmapAlphaMode.PREMULTIPLIED
        )
        result = await engine.recognize_async(bmp)
        text = (result.text or "").strip()
        lang_tag = engine.recognizer_language.language_tag
        ok = "secret" in text.lower() or "capcut" in text.lower()
        return ok, f"WinRT OCR ({lang_tag}) recognized: {text!r}"

    return asyncio.run(_run())


def main() -> int:
    import cv2
    import numpy as np
    import psutil
    import pydantic
    import rapidfuzz
    import scipy

    cv2.setNumThreads(2)

    print("=== PulseScope Offline Environment Verification ===")
    print(f"Python:   {sys.version.split()[0]} ({platform.architecture()[0]})")
    print(f"Host OS:  {platform.platform()}")

    isa = detect_cpu_isa()
    isa_str = ", ".join(f"{k.upper()}={'YES' if v else 'NO'}" for k, v in isa.items())
    print(f"CPU ISA:  {isa_str}")
    if not isa.get("avx2", False):
        print("Notice:   Non-AVX2 host detected -> SSE4.2 featherweight path active.")

    vm = psutil.virtual_memory()
    proc_rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
    print(
        f"Memory:   Total={vm.total / (1024**3):.2f} GB | "
        f"Available={vm.available / (1024**3):.2f} GB | "
        f"Verifier RSS={proc_rss_mb:.1f} MB"
    )
    print(
        f"Libs:     numpy={np.__version__}, scipy={scipy.__version__}, "
        f"cv2={cv2.__version__}, pydantic={pydantic.__version__}, "
        f"rapidfuzz={rapidfuzz.__version__}"
    )

    failures: list[str] = []

    # Verify zero banned packages installed in active environment
    def _pkg_installed(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except (ModuleNotFoundError, ValueError):
            return False

    present_banned = [pkg for pkg in BANNED_PACKAGES if _pkg_installed(pkg)]
    if present_banned:
        failures.append(f"Banned heavy/cloud packages present: {present_banned}")
    else:
        print("Policy:   Zero banned packages present [OK]")

    # Verify FFmpeg & FFprobe
    for tool in ("ffmpeg", "ffprobe"):
        path = resolve_binary(tool)
        if not path:
            failures.append(f"Missing required binary: {tool}")
            continue
        res = subprocess.run(
            [str(path), "-version"], capture_output=True, text=True, check=False
        )
        first_line = res.stdout.splitlines()[0] if res.stdout else "unknown"
        if res.returncode != 0:
            failures.append(f"{tool} failed with code {res.returncode}")
        else:
            print(f"Binary:   {tool} -> {path} ({first_line})")

    # Verify OpenCV YuNet ONNX loads and runs cleanly (SSE-safe)
    if not YUNET_PATH.is_file():
        failures.append(f"Missing YuNet model: {YUNET_PATH}")
    else:
        try:
            detector = cv2.FaceDetectorYN.create(
                str(YUNET_PATH), "", (360, 640), 0.65, 0.3, 50
            )
            dummy = np.zeros((640, 360, 3), dtype=np.uint8)
            detector.detect(dummy)
            print(f"YuNet:    Loaded & executed cleanly ({YUNET_PATH.stat().st_size} bytes) [OK]")
        except Exception as exc:
            failures.append(f"YuNet load/inference failed: {exc}")

    # Verify offline OCR (WinRT primary, pytesseract fallback)
    winrt_ok, winrt_msg = verify_winrt_ocr()
    if winrt_ok:
        print(f"OCR:      {winrt_msg} [OK]")
    else:
        tess_path = resolve_binary("tesseract")
        if tess_path:
            print(f"OCR:      WinRT fallback ({winrt_msg}); Tesseract found at {tess_path} [OK]")
        else:
            print(f"OCR:      WARNING: {winrt_msg}; CV2 morphological text detector will run.")

    # Verify offline ASR readiness (portable whisper-cli or Microsoft-signed Windows SAPI5)
    whisper_model = MODELS_DIR / "ggml-tiny.en-q5_1.bin"
    whisper_cli = resolve_binary("whisper-cli")
    asr_ready = False
    if whisper_cli and whisper_model.is_file():
        try:
            wres = subprocess.run([str(whisper_cli), "--help"], capture_output=True, text=True, check=False)
            if wres.returncode == 0:
                print(f"ASR:      whisper-cli -> {whisper_cli} + {whisper_model.name} [OK]")
                asr_ready = True
        except OSError:
            pass
    if not asr_ready and sys.platform == "win32":
        ps_check = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Add-Type -AssemblyName System.Speech; ([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | ForEach-Object { $_.Culture.Name }) -join ','",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        cultures = ps_check.stdout.strip()
        if ps_check.returncode == 0 and cultures:
            print(f"ASR:      Windows SAPI5 Offline Dictation ({cultures}) [OK]")
            asr_ready = True
    if not asr_ready:
        failures.append("No usable offline ASR engine detected (neither whisper-cli nor Windows SAPI5).")

    final_rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
    print(f"Peak RSS: {final_rss_mb:.1f} MB (Budget <= 400.0 MB)")
    if final_rss_mb > 400.0:
        failures.append(f"Verifier RSS {final_rss_mb:.1f} MB exceeded 400 MB budget")

    if failures:
        print("\nVERIFICATION FAILED:")
        for item in failures:
            print(f"  - {item}")
        return 1

    print("\nALL OFFLINE ENVIRONMENT CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
