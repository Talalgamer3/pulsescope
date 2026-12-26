# ADR-001: Featherweight 100% Offline & CapCut-First Prototype Architecture

- **Status:** APPROVED & LOCKED
- **Date:** 2026-11-25
- **Project:** PulseScope — Pre-Publish Flight Simulator (Prototype v1)
- **Target ICP (Prototype):** CapCut Desktop & CapCut Mobile Short-Form Creators / Editors

---

## 1. Locked Founder Decisions

1. **Product Positioning (Decision 1 — GO):** 3-Layer Pre-Publish Flight Simulator outputting **3 Orthogonal Clearances** (`Ingest Hygiene`, `3s Cohort Clarity`, `Retention Architecture`) + timestamped fixes. Single "Virality Score" or "Predicted Views" is strictly prohibited.
2. **Runtime Mode (Decision 2 — 100% OFFLINE):** Zero cloud inference, zero outbound API calls (`NO` Gemini API, `NO` OpenAI/Groq API, `NO` telemetry). Every stage runs 100% offline on local CPU.
3. **Workflow Target (Decision 3 — CAPCUT-FIRST):** All safe-zone rules, export diagnostics, watermark checks, timecodes (`MM:SS:FF`), and fix instructions map directly to **CapCut Desktop & Mobile** UI controls and keyboard shortcuts.
4. **Hard Scope Cuts (Decision 4 — GO):** No predicted view counts, no built-in video editor, no OAuth social auto-publishing, no direct mutation of encrypted CapCut v6.0+ `draft_content.json` files.
5. **Validation Gate (Decision 5 — GO):** Mandatory **30-Video Headless Adversarial Benchmark** must pass before any Phase 4 Frontend HUD work begins.

---

## 2. Host Hardware Reality & Strict Engineering Constraints

Hardware inspection of the development/target host detected:
- **CPU:** `Intel(R) Celeron(R) CPU 5205U @ 1.90GHz` (`2 Physical Cores / 2 Logical Threads`)
- **CPU ISA Warning:** Comet Lake Celeron **lacks `AVX` and `AVX2`** (supports up to `SSE4.2`). Binaries compiled strictly with `-mavx2` will crash immediately with Windows exit code `0xC000001D` (`STATUS_ILLEGAL_INSTRUCTION`).
- **Physical RAM:** `3.77 GB Total` (~1.0–1.3 GB free user-space headroom under Windows + IDE).
- **GPU:** `Intel(R) UHD Graphics` (Integrated, zero CUDA).

### Non-Negotiable Resource Budgets
| Constraint | Hard Ceiling | Enforcement Mechanism |
| :--- | :--- | :--- |
| **Peak Process RSS Memory** | **`<= 550 MB`** | Sequential stage execution; stream frames via generators; run ASR in isolated child subprocess that exits before Layer 3 NLP starts; call `gc.collect()` between stages. |
| **Thread Concurrency** | **`OMP_NUM_THREADS=2`** | Pin `OMP_NUM_THREADS=2`, `OPENBLAS_NUM_THREADS=2`, `cv2.setNumThreads(2)` to prevent 2-core context-switch thrashing. |
| **Wall-Clock Latency (45s 1080p clip)** | **`<= 25s` on Celeron 2C** (`<= 6s` on 8C CPU) | Downsample Layer 2 video stream to `180x320 @ 10 fps` via FFmpeg pipe; sample Layer 1 Safe-Zone frames at `2 fps` (`360x640`). |
| **ISA Safety** | **SSE4.2 Baseline** | Verify every native binary (`ffmpeg`, `opencv-python-headless`, `whisper-cli`, `tesseract`) via `scripts/verify_offline_env.py` before running pipelines. |

---

## 3. Approved vs. Banned Dependency Matrix

### BANNED in Prototype (Will Crash or Violate Offline Mandate)
- `torch`, `torchvision`, `torchaudio` (`>800 MB` RAM overhead + AVX2 crash hazards)
- `paddlepaddle`, `paddleocr` (`>900 MB` RAM + AVX traps)
- `mediapipe` Python wheel (heavy protobuf/TFLite graph overhead when OpenCV `YuNet` is `230 KB`)
- `ollama` / `7B+` local VLMs (`>4.5 GB` RAM -> instant OS swap freeze on `3.77 GB` RAM)
- `openai`, `google-genai`, `groq`, `anthropic`, `requests` to external inference endpoints

### APPROVED Featherweight Stack
- **Python:** `3.11` or `3.12` (64-bit) managed via `uv` or standard `venv`
- **Media Demux & Audio Gate:** Static `ffmpeg` + `ffprobe` CLI (`ebur128`, `blackdetect`, `freezedetect`, raw `rgb24`/`gray` frame pipe)
- **Vision & Face Detection:** `opencv-python-headless` (`cv2.FaceDetectorYN` with `face_detection_yunet_2023mar.onnx` — `230 KB` model, SSE baseline safe)
- **Offline OCR (Dual-Stage):**
  1. OpenCV morphological text-stroke detector (catches stylized CapCut captions in `<8ms`/frame)
  2. `winocr` (Windows native `Windows.Media.Ocr` WinRT API — `0 MB` download, `<35 MB` RAM) as primary on Windows, with `pytesseract` (`Tesseract 5` int8 `eng.traineddata` — `15 MB`) as offline fallback
- **Offline Word-Timestamped ASR:** `whisper.cpp` portable x64 CLI (`whisper-cli.exe` built without mandatory AVX2, running `ggml-tiny.en-q5_1.bin` [`31 MB`]) invoked via subprocess (`-ojf -ml 1 -t 2`)
- **Audio & Prosody Math:** `numpy` + `scipy` (`scipy.io.wavfile`, `scipy.signal` butterworth bandpass + autocorrelation F0 pitch tracker)
- **Cognitive & Narrative Engine:** `rapidfuzz` (C++ Levenshtein token sync) + deterministic **Hook/Loop/Cohort Finite-State Lexicon & Prosody Scorer** (plus optional plug-in interface for a `350 MB` `Qwen2.5-0.5B-Instruct-Q4_K_M.gguf` text helper on machines with `>=8 GB` RAM, disabled by default on `<6 GB` RAM hosts)
- **Schemas & CLI:** `pydantic>=2.7`, `typer`, `rich`
