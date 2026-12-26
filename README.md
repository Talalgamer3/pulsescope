# PulseScope — Pre-Publish Video Flight Simulator

> **CapCut-first, offline-capable pre-publish video diagnostic platform** combining psychophysics modeling, audio/prosody analysis, safe-zone OCR, and an interactive 3D Retention Terrain Studio HUD.

---

## Goal

Creators usually discover why viewers drop off only *after* publishing. **PulseScope** runs a pre-publish diagnostic pass on short-form vertical videos and outputs **three orthogonal clearances** instead of a single vanity "virality score":

1. **Ingest Hygiene** — Container/stream inspection, audio loudness & clipping checks (`ebur128`), VFR/HDR warnings, and CapCut UI safe-zone occlusion detection.
2. **3s Cohort Clarity** — Offline face detection (OpenCV YuNet), morphological + Windows OCR/Tesseract caption detection, word-timestamped speech alignment (`whisper.cpp`), and opening hook clarity checks.
3. **Retention Architecture** — Psychophysics modeling (Weibull survival curves & visual saliency math), prosody/pitch dynamics, cognitive-load tracking, narrative heuristics, and timestamped CapCut fix sheets (`MM:SS:FF`).

---

## Architecture

| Layer | Path | Purpose |
| :--- | :--- | :--- |
| **Phase 1 — Ingest & Hygiene** | `src/pulsescope/phase1/` | FFmpeg/FFprobe stream inspector, audio hygiene, OpenCV YuNet face detection, dual-stage OCR, CapCut safe-zone overlay checks |
| **Phase 2 — Psychophysics & Retention** | `src/pulsescope/phase2/` | Offline ASR (`whisper.cpp`), prosody analyzer, cognitive load, narrative heuristics, archetype fusion, psychophysics retention curves, CapCut flight-sheet exporter |
| **API & Optional AI Council** | `src/pulsescope/api/` | FastAPI server, HTTP range media streaming, job store, folder watcher, API key panel, optional `google-genai` AI Council review |
| **3D Studio HUD** | `frontend/` | React 18 + TypeScript + Vite + Three.js + GSAP HUD featuring `RetentionTerrain3D`, `SafeZoneOverlay`, `VideoStage`, `FixQueue`, and `ClearanceStrip` |
| **Tests & Scripts** | `tests/`, `scripts/` | `pytest` unit/API/benchmark suites and PowerShell offline environment setup |

---

## Hardware & Offline Design

Designed around a lightweight local CPU footprint (`docs/ADR-001-OFFLINE-CAPCUT-ARCHITECTURE.md`):
- Peak RSS memory kept under `550 MB` via sequential stage execution and subprocess ASR isolation.
- Zero heavy ML runtimes (`torch`, `paddlepaddle`, `mediapipe`, local 7B+ VLMs are excluded).
- `face_detection_yunet_2023mar.onnx` (`~220 KB`) is included in `models/`; the larger Whisper model (`ggml-tiny.en-q5_1.bin`, `~31 MB`) and test `.mp4` fixtures are excluded from Git.

---

## Quickstart

### Backend (Python 3.11–3.12)

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -e ".[dev]"
pytest
```

Start the FastAPI backend:

```bash
uvicorn pulsescope.api.server:app --host 127.0.0.1 --port 8000
```

### Frontend (Node.js 20+)

```bash
cd frontend
npm install
npm run dev
```

The Studio HUD runs on `http://127.0.0.1:5173`.

---

## Notes on Optional Assets

- Place `ggml-tiny.en-q5_1.bin` inside `models/` for local `whisper.cpp` transcription.
- Place any API key for the optional AI Council inside a local `.env` file (ignored by Git).
- Detailed architecture notes live in [docs/ADR-001-OFFLINE-CAPCUT-ARCHITECTURE.md](docs/ADR-001-OFFLINE-CAPCUT-ARCHITECTURE.md) and the `docs/PHASE_*_SPEC.md` files.
