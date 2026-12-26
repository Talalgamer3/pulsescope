# Neon & Hydrogen Execution Prompts — PulseScope (100% Offline, CapCut-First Prototype)

> **Handoff Order:** Run **Prompt 0 + Prompt 1** first (Phase 1: Bootstrap + Layer 1 & Layer 2 + Day-3 Gate). Only after `pytest tests/test_phase1_gate.py` is 100% green, run **Prompt 2** (Phase 2: Offline Layer 3 + CapCut Exporter + Day-6 Benchmark Harness).

---

## PROMPT 0 & 1 — Phase 1 Execution Prompt (Send to Neon / Hydrogen First)

```markdown
### ROLE & OBJECTIVE
You are the Principal Systems & Computer Vision Engineer building **Phase 1 (`pulsescope.phase1`)** of **PulseScope — Pre-Publish Flight Simulator (CapCut-First, 100% Offline Prototype)** inside `c:\Users\hadda\Desktop\audio`.

Before writing a single line of code, READ these two locked specification files in full:
1. `docs/ADR-001-OFFLINE-CAPCUT-ARCHITECTURE.md`
2. `docs/PHASE_1_SPEC.md`

### CRITICAL HARDWARE & OFFLINE CONSTRAINTS (NON-NEGOTIABLE)
- **Target Host Hardware:** Intel Celeron 5205U (2 Cores / 2 Threads @ 1.90GHz, **NO AVX / NO AVX2** — SSE4.2 max!), **3.77 GB Total Physical RAM**, Intel UHD Integrated Graphics (NO CUDA), Windows PowerShell.
- **100% Offline Runtime:** ZERO outbound API calls (`no` OpenAI, Gemini, Groq, or cloud endpoints during analysis).
- **Hard Memory Ceiling:** Peak process RSS MUST stay **`<= 400 MB`** during Phase 1. Stream video frames via FFmpeg pipes (`generator` pattern — hold at most 2 frames in RAM at once), pin `OMP_NUM_THREADS=2`, `OPENBLAS_NUM_THREADS=2`, `cv2.setNumThreads(2)`, and run `gc.collect()` between stages.
- **BANNED Packages:** Do NOT install `torch`, `torchvision`, `torchaudio`, `paddlepaddle`, `paddleocr`, `mediapipe`, or `ollama`. They will exceed RAM or crash with `0xC000001D` (`STATUS_ILLEGAL_INSTRUCTION`) on non-AVX2 CPUs.
- **Approved Stack:** Python 3.11/3.12 (`uv` or `venv`), static `ffmpeg`/`ffprobe`, `opencv-python-headless` (including `cv2.FaceDetectorYN` with `face_detection_yunet_2023mar.onnx`), `winocr` (Windows native WinRT `Windows.Media.Ocr` as primary, `pytesseract` fallback), `numpy`, `scipy`, `pydantic>=2.7`, `typer`, `rich`, `psutil`, `pytest`.

### DELIVERABLES TO IMPLEMENT IN THIS SESSION
1. **Environment Bootstrap & ISA Verifier (`scripts/bootstrap_offline.ps1` & `scripts/verify_offline_env.py`):**
   - Check/install Python 3.11+ & FFmpeg Essentials (`winget` or portable local `./bin/`), create `.venv`, install lightweight dependencies, download `face_detection_yunet_2023mar.onnx` (`230 KB`) into `./models/` during setup.
   - `verify_offline_env.py` must verify CPU flags, test `cv2`, `ffmpeg`, `ffprobe`, `winocr`/`pytesseract`, and print available free RAM without crashing.
2. **Typed Schemas & CapCut Utilities (`src/pulsescope/schemas/` & `src/pulsescope/utils/`):**
   - Implement exact `MM:SS:FF` frame-accurate CapCut timecode conversion (`timecode.py`).
   - Implement `DiagnosticEvent`, `Layer1Report`, `Layer2Report`, and `Phase1Bundle` Pydantic v2 schemas matching `docs/PHASE_1_SPEC.md` Section 5.
3. **Layer 1 — CapCut Hygiene & Safe-Zone Gate (`src/pulsescope/phase1/`):**
   - `stream_inspector.py`: Detect non-9:16 aspect, `CAPCUT_SMART_HDR_TRAP` (`bt2020`/`arib-std-b67`/`smpte2084`), `VARIABLE_FRAMERATE_DRIFT`, `FAKE_60FPS_INTERPOLATION`, `FAKE_4K_UPSCALE_BLOAT`, and `LOW_RESOLUTION_SOFT`, each with exact CapCut UI fix recipes.
   - `audio_hygiene.py`: Parse `ffmpeg -af ebur128=peak=true` for Integrated LUFS, True Peak dBTP, LRA; extract temporary `16kHz` mono `.wav`; compute `300–3400 Hz` speech-band vs out-of-band SNR (`VOCAL_DROWNED_BY_BGM`). Handle audio-less videos gracefully.
   - `safezone_capcut.py`: Stream `360x640` frames at `2.0 fps` (+ head/tail native frames). Run `YuNet` face box + OpenCV morphological text-region + `winocr` extraction against normalized safe-zone polygons (`tiktok`, `reels`, `shorts`, `universal_capcut`). Persist `ocr_timeline` for Phase 2. Detect `CAPCUT_END_SLATE_DETECTED`, corner watermarks, `TRAILING_BLACK_OR_FREEZE`, and `loop_continuity_score`.
4. **Layer 2 — Sensory & Pacing Oscilloscope (`sensory_oscilloscope.py`):**
   - Stream `180x320` frames at `10.0 fps`. Use `calcOpticalFlowPyrLK` + RANSAC `estimateAffinePartial2D` to strictly separate `camera_shake_score` (high-freq jitter >= 4 Hz, penalized) from `controlled_camera_motion` (smooth zoom/pan) and `subject_motion_score` (foreground residual).
   - Detect `ShotCut` events (HSV Bhattacharyya + Luma jump), `STATIC_VISUAL_DEAD_ZONE` (`>4.5s`), `OVER_EDIT_WHIPLASH`, `INTRO_DEAD_AIR` (`>0.30s` at `00:00:00`), `MID_CLIP_DEAD_AIR` (`>0.40s`), and `cut_audio_sync_score` (`±120ms` Spectral Flux alignment).
5. **Synthetic Defect Generator & Day-3 Validation Suite (`scripts/generate_phase1_fixtures.py` & `tests/test_phase1_gate.py`):**
   - Programmatically synthesize all 5 test fixture `.mp4` videos via FFmpeg (`drawtext`, `ebur128`/`volume`, color metadata tags, leading silence, synthetic jitter, dark `"CapCut"` end-slate).
   - Run `pytest tests/test_phase1_gate.py -v` and verify **100% pass rate**, `0` false positives on `fixture_clean_capcut.mp4`, `peak_rss_mb <= 400 MB`, and `wall_time_sec <= 12.0s` on a 30s 1080p30 clip.

### DEFINITION OF DONE
Do not stop until `verify_offline_env.py` and `pytest tests/test_phase1_gate.py` both exit `0` with full telemetry printed. Output a concise summary of test results, wall-clock speed, and peak RSS memory.
```

---

## PROMPT 2 — Phase 2 Execution Prompt (Send to Neon / Hydrogen After Phase 1 Passes)

```markdown
### ROLE & OBJECTIVE
You are the Cognitive Systems & Psycholinguistics Lead Engineer building **Phase 2 (`pulsescope.phase2`)** of **PulseScope — Pre-Publish Flight Simulator (CapCut-First, 100% Offline Prototype)** inside `c:\Users\hadda\Desktop\audio`.

First, READ in full:
1. `docs/ADR-001-OFFLINE-CAPCUT-ARCHITECTURE.md`
2. `docs/PHASE_2_SPEC.md`
3. Existing Phase 1 schemas and pipeline in `src/pulsescope/`.

### CRITICAL HARDWARE & OFFLINE CONSTRAINTS
- **100% Offline Execution:** Zero network calls during `pulsescope analyze` or `pulsescope benchmark` (enforce via monkeypatched socket block in tests!).
- **CPU / RAM Safety (`Intel Celeron 5205U`, NO AVX2, `3.77 GB RAM`):**
  - Peak RSS across the entire Phase 1 + Phase 2 run MUST remain **`<= 550 MB`**.
  - Run `whisper.cpp` (`whisper-cli.exe` compiled portable/SSE4.2-safe + `ggml-tiny.en-q5_1.bin` [`31 MB`]) inside a **short-lived child subprocess** (`-ojf -ml 1 -sow -t 2 -np`) on the Phase 1 `16kHz` `.wav` file so its ~180 MB memory is 100% freed by the OS before Python runs prosody and narrative scoring!
  - Use `rapidfuzz` + pure `numpy`/`scipy` for prosody, Cognitive Load Index ($CLI_t$), and finite-state narrative scoring. Do NOT load PyTorch or multi-GB LLMs.

### DELIVERABLES TO IMPLEMENT IN THIS SESSION
1. **Offline Word-Timestamped ASR (`src/pulsescope/phase2/asr_offline.py`):**
   - Extend `scripts/bootstrap_offline.ps1` to fetch/verify portable SSE4.2-compatible `whisper-cli.exe` and `models/ggml-tiny.en-q5_1.bin` (with CPU ISA test ensuring zero `0xC000001D` illegal-instruction errors).
   - Parse word-level `[start_sec, end_sec, word, confidence]` tokens and gracefully route non-speech/music-only clips (`word_count < 5` or `speech_coverage_ratio < 0.12`) without crashing.
2. **Acoustic Prosody & Rhetorical Pause Engine (`prosody_analyzer.py`):**
   - Implement normalized autocorrelation F0 pitch tracking (`75–400 Hz`) over voiced spans to compute IQR-robust `pitch_std_semitones` (flagging `<1.35` monotone delivery vs rewarding `>2.20` expressive storytelling).
   - Reclassify deliberate `0.38s–0.70s` pauses preceded by interrogatives/contrastive tokens/pitch rises into `DRAMATIC_MICRO_PAUSE` instead of sloppy dead-air penalties.
3. **Deterministic Cognitive Load Index (`cognitive_load.py`):**
   - Compute per-second $CLI_t \in [0, 100]$ combining `WPM_t` (`>190 WPM` overload; `<105 WPM` sluggish flag), CapCut simultaneous caption word count (`CAPCUT_CAPTION_WALL_OF_TEXT` at `>=9` words), `rapidfuzz.fuzz.token_set_ratio` ASR-vs-OCR split-attention desynchronization, and rolling cut density.
4. **Cohort Clarity, Hook Grammar & Open-Loop FSM (`narrative_heuristics.py`):**
   - **0–5s Cohort Clarity Scorer:** Strip stopwords + 150-word vague clickbait stoplist (`"wait"`, `"crazy"`, `"bro"`, `"watch till end"`, etc.) and score concrete domain tokens (`COHORT_SEMANTIC_VACUUM` if `0` domain tokens in `0–5s`).
   - **0–3.5s Hook Scorer:** Score curiosity-gap/cataphoric patterns, numbers/stakes, visual-text anchor, and throat-clearing penalties (`"hey guys welcome back"`).
   - **Middle Sag & Premature Payoff Detector:** Flag `MIDDLE_TENSION_SAG` (`>9s` without pivot/escalation on `>=20s` clips), `PREMATURE_PAYOFF_OR_OUTRO_BLEED` (closure/CTA fluff before `82%` runtime or `>2.5s` tail), and `MISSING_SHARE_OR_SAVE_TRIGGER`.
5. **4-Archetype Router, Fusion Scorer & CapCut Exporter (`archetype_fusion.py`, `capcut_exporter.py`, `cli.py`):**
   - Classify into `TALKING_HEAD_STORY`, `FAST_EDUTAINMENT`, `VISUAL_MONTAGE_DEMO`, or `CAPCUT_TEXT_SLIDESHOW` and apply exact weight matrix from `docs/PHASE_2_SPEC.md` Section 4.
   - Output **3 Orthogonal Clearances** (`Ingest Hygiene`, `3s Cohort Clarity`, `Retention Architecture`) + `flight_report.json` + `CapCut_Flight_Sheet.md` + `CapCut_Timeline_Markers.csv` (`MM:SS:FF` timecodes + exact CapCut recipes).
   - Provide CLI commands: `pulsescope analyze <video.mp4> --preset universal_capcut` and `pulsescope benchmark --manifest <manifest.json>`.
6. **Day-6 Adversarial Benchmark Harness & CI Gate (`tests/test_phase2_unit.py` & `tests/benchmark_30_corpus.py`):**
   - Build the full 30-video `manifest.json` runner computing Bucket C recall, Talking-Head vs Shaky-Flop separation delta, Spearman $\rho$, Peak RSS, and 2-run bit-identical repeatability.
   - Include a synthesized adversarial smoke test (calm expressive speech + strong hook clip vs shaky high-cut throat-clearing semantic-vacuum clip, synthesized offline via Windows SAPI5 `System.Speech.Synthesis` + FFmpeg) verifying calm talking-head beats chaotic trash deterministically!

### DEFINITION OF DONE
Run `pytest tests/ -v` (with outbound network sockets blocked in test fixture) until 100% green, `0.00` repeatability variance across duplicate runs, and `Peak RSS <= 550 MB`. Report final metrics and exact CLI usage instructions for running the 30-Video Real Corpus Gate.
```
