# Neon & Hydrogen Execution Prompts — Phase 3 & Phase 4 (Single-Process Server + Anthropic Editorial HUD)

> **Execution Sequence:**
> 1. Send **Prompt A (Phase 3)** first. Verify `pytest tests/ -v` passes 100% (including the new `NON_SPEECH` `VOCAL_DROWNED_BY_BGM` suppression test, HTTP `206` video range streaming, SSE events, CSV/MD export endpoints, and CapCut Folder Watcher test).
> 2. Send **Prompt B (Phase 4)** second. Build `frontend/` into `frontend/dist/`, verify zero external CDN requests, and verify `pulsescope ui` serves the full application within `<= 600 MB` combined RSS.

---

## PROMPT A — Phase 3: Backend API, Non-Speech Bugfix, Folder Watcher & Single-Server Packaging

```markdown
### ROLE & OBJECTIVE
You are the Principal Backend & Systems Engineer implementing **Phase 3 (`pulsescope.api` + `pulsescope ui`)** of **PulseScope — Pre-Publish Flight Simulator (CapCut-First, 100% Offline Prototype)** inside `c:\Users\hadda\Desktop\audio`.

Before writing any code, READ in full:
1. `docs/ADR-001-OFFLINE-CAPCUT-ARCHITECTURE.md`
2. `docs/PHASE_3_SPEC.md`
3. `src/pulsescope/phase2/archetype_fusion.py`, `src/pulsescope/phase2/pipeline.py`, `src/pulsescope/phase1/pipeline.py`, and `src/pulsescope/cli.py`.

### CRITICAL HARDWARE & OFFLINE CONSTRAINTS (NON-NEGOTIABLE)
- **Host Hardware:** Intel Celeron 5205U (2 Cores, **NO AVX2** — SSE4.2 max), `3.77 GB` total RAM, Windows Smart App Control = Enforcement Mode 1.
- **100% Offline:** Zero cloud APIs or external network calls. Bind server strictly to `127.0.0.1` by default.
- **Dependencies:** Add ONLY pure-Python approved packages (`fastapi>=0.111,<1.0`, `uvicorn>=0.30,<1.0`, `python-multipart>=0.0.9,<1.0`, and `httpx>=0.27,<1.0` in `[project.optional-dependencies].dev`). Do NOT install native file-watcher DLLs (`watchdog`) or heavy frameworks that risk Smart App Control blocks.
- **Memory Budget:** Single `uvicorn` worker (`workers=1`), `asyncio.Semaphore(1)` sequential job execution lock, streamed `1 MB` chunked file uploads, bounded `15`-job LRU history, and `gc.collect()` after each job (`Peak Server RSS <= 300 MB`).

### DELIVERABLES TO IMPLEMENT IN THIS SESSION
1. **Real-Video Field Bugfix (`VOCAL_DROWNED_BY_BGM` Suppression on Non-Speech Videos):**
   - Add `@property def is_non_speech(self) -> bool` on `ASRReport` in `src/pulsescope/schemas/phase2_models.py` (`(not self.is_speech_driven) or (self.speech_coverage_ratio < 0.12)`).
   - In `src/pulsescope/phase2/archetype_fusion.py` (`fuse_flight_report`), when `layer3.asr.is_non_speech` is `True`:
     1. Strip `VOCAL_DROWNED_BY_BGM` from `merged_diags`.
     2. Recompute `l1_status, l1_score = _score_layer1(merged_diags)` (imported from `pulsescope.phase1.pipeline`) and update BOTH `layer1_hygiene` (`model_copy(update={"status": l1_status, "score": l1_score})`) and `hygiene_clearance` so silent/music-only B-roll edits do not keep a stale `-15` Layer 1 penalty!
   - Add optional `progress_callback: Callable[[str, int, str], None] | None = None` to `run_phase1` and `run_flight_analysis` emitting stage progress (`10%` -> `100%`) without breaking any existing callers.

2. **FastAPI Single-Process Server (`src/pulsescope/api/`):**
   - `job_store.py`: Thread/async-safe bounded job store (`max 15` jobs) + `asyncio.Semaphore(1)` sequential worker running `run_flight_analysis` in `asyncio.to_thread(...)` + pub/sub broadcaster for SSE clients.
   - `media_range.py`: RFC 7233 HTTP `206 Partial Content` byte-range video endpoint (`GET /api/media/{job_id}`) streaming `64 KB` chunks with `Accept-Ranges: bytes` and `Content-Range` headers for smooth `60fps` HTML5 `<video>` scrubbing.
   - `folder_watcher.py`: Pure-Python `2.0s` `os.scandir()` watcher for CapCut export directories. Enforce stability gate (**two consecutive `2.0s` polls with identical `(st_size > 1024, st_mtime_ns)` + readable file handle check**) to prevent `moov atom not found` race conditions while CapCut is mid-export, then auto-enqueue and broadcast `watch_detected` / `job_completed` SSE events.
   - `server.py`: Implement all routes in `docs/PHASE_3_SPEC.md` Section 2.2 (`/api/health`, `POST /api/analyze/upload`, `POST /api/analyze/local`, `POST /api/jobs/{job_id}/represet`, `GET /api/jobs`, `GET /api/jobs/{job_id}`, `GET /api/events` SSE, `GET /api/media/{job_id}`, `GET /api/jobs/{job_id}/export/csv`, `GET /api/jobs/{job_id}/export/md`, `POST /api/watch`), plus static mount of `frontend/dist` at `/` (serving a clean warm-editorial placeholder page if `frontend/dist/index.html` has not been built yet).

3. **CLI `pulsescope ui` Command (`src/pulsescope/cli.py`):**
   - Add `pulsescope ui --host 127.0.0.1 --port 8420 --watch <optional_dir> --preset universal_capcut [--no-browser]` launching `uvicorn` in-process and opening the default browser once ready.

4. **Automated Phase 3 Validation Suite (`tests/test_phase3_api.py`):**
   - Verify `VOCAL_DROWNED_BY_BGM` is suppressed AND `hygiene_clearance.score == 100` (`PASS`) on a non-speech music-heavy fixture (`SNR < 0 dB`, `0` spoken words) while still firing on a speech-driven clip with loud BGM!
   - Verify `/api/health`, `POST /api/analyze/local`, `POST /api/analyze/upload`, job completion polling, HTTP `206` `Range: bytes=0-1023` video streaming, `.csv` & `.md` export downloads, and `folder_watcher` stability-gate auto-ingest!

### DEFINITION OF DONE
Install new pure-Python dependencies into `.venv`, run `pytest tests/ -v` across ALL Phase 1, Phase 2, Day-6 Benchmark, and Phase 3 API tests until 100% green with `Peak RSS <= 350 MB`. Report test counts, wall-clock runtime, and peak RSS.
```

---

## PROMPT B — Phase 4: Claude / Anthropic Warm Editorial React + Canvas Oscilloscope UI

```markdown
### ROLE & OBJECTIVE
You are the Principal Product Designer & Frontend Graphics Engineer building **Phase 4 (`frontend/` -> `frontend/dist/`)** of **PulseScope — Pre-Publish Flight Simulator (CapCut-First, 100% Offline Prototype)** inside `c:\Users\hadda\Desktop\audio`.

Before writing any code, READ in full:
1. `docs/PHASE_4_UI_SPEC.md`
2. `docs/PHASE_3_SPEC.md`
3. `src/pulsescope/api/server.py`, `src/pulsescope/config.py`, and `src/pulsescope/schemas/phase2_models.py`.

### CRITICAL HARDWARE, OFFLINE & DESIGN CONSTRAINTS (NON-NEGOTIABLE)
1. **100% Offline Bundle (`Zero External Requests`):**
   - Do NOT reference `fonts.googleapis.com`, external icon CDNs, Tailwind Play CDNs, or remote scripts anywhere in HTML/CSS/TS. Bundle `lucide-react` locally and use the offline editorial font stack defined in `docs/PHASE_4_UI_SPEC.md`.
2. **Host Build Safety (Windows Smart App Control + Non-AVX2 Celeron 5205U):**
   - Use `C:\Program Files\nodejs\node.exe` & `npm` inside `frontend/` with Vite + React 18 + TypeScript (`@vitejs/plugin-react` Babel/JS plugin, NOT native `@vitejs/plugin-react-swc`).
   - If Windows Smart App Control (`os error 4551`) or non-AVX2 CPU blocks native `@rollup/rollup-win32-x64-msvc` or `@esbuild/win32-x64`, switch immediately to `@rollup/wasm-node` / `esbuild-wasm` (or pure-JS Rollup/esbuild build script) so `npm run build` compiles cleanly into `frontend/dist/` using signed `node.exe`!
3. **Aesthetic Direction — Claude / Anthropic Warm Editorial Studio:**
   - Strictly apply the exact tokens from `docs/PHASE_4_UI_SPEC.md`: Warm Parchment canvas (`#FAF9F5`), Soft Cream cards (`#F3F1EC`), `1px` Warm Sand borders (`#E5E2D9`), Deep Charcoal ink (`#191918`), Muted Slate secondary (`#5C5952`), Anthropic Terracotta (`#D97757` / `#C46344`), Sage Olive `[PASS]` (`#3D7A5A`), Warm Ochre `[WARN]` (`#B8791F`), and Muted Brick `[FAIL]` (`#B83A3A`).
   - Editorial serif display titles, crisp humanist sans-serif CapCut recipes, and `tabular-nums` monospace for every `MM:SS:FF` playhead timecode. Zero dark-mode neon clutter.
4. **Combined Memory & CPU Budget (`<= 600 MB` Combined RSS):**
   - Build static production assets into `frontend/dist/` so FastAPI serves the entire app from one process on `http://127.0.0.1:8420`.
   - Use the **dual-layer `<canvas>` architecture** (`staticCanvas` for tracks + transparent `overlayCanvas` for the `60fps` `requestAnimationFrame` Terracotta playhead needle) with **zero 60fps React `setState` re-renders**.

### DELIVERABLES TO IMPLEMENT IN THIS SESSION
1. ** Editorial Header & Live SSE Ingestion (`HeaderBar.tsx`, `AnalysisProgressBanner.tsx`):**
   - Drag-and-drop / file picker (`POST /api/analyze/upload`), local path / recent session switcher (`GET /api/jobs`), live Folder Watch indicator, live SSE stage progress bar (`GET /api/events`), Safe-Zone preset switcher (`Universal CapCut`, `TikTok`, `Reels`, `Shorts`), plus `Flight Sheet (.md)` and Terracotta `Export CapCut Markers (.csv)` download actions.
2. **Three Orthogonal Flight Clearances Strip (`ClearanceStrip.tsx`):**
   - Warm Cream cards for **Ingest & CapCut Hygiene**, **3s Seed Cohort Clarity** (with inferred topic pills), and **Retention Architecture** (with `content_archetype` & Hook/Prosody/Narrative subscores) + technical spec bar (`LUFS`, `dBTP`, `WPM`, `PitchStd`, `MeanCLI`).
3. **Left Stage — `9:16` Video Preview + Interactive Safe-Zone SVG HUD (`VideoStage.tsx`, `SafeZoneOverlay.tsx`):**
   - Aspect-locked `9:16` `<video>` streaming via HTTP `206` (`/api/media/{job_id}`), custom transport (`Play/Pause` + `Space`, live `MM:SS:FF` playhead, `-1f` `[` / `+1f` `]` frame steppers, Safe-Zone Chrome toggle).
   - Realistic translucent SVG platform chrome (`TikTok / Reels / Shorts / Universal` top header, right icon stack, bottom caption/Shop drawer) + live `ocr_timeline` bounding boxes (`±0.30s` around `currentTime`) pulsing Muted Brick `#B83A3A` when occluded outside the active safe zone.
4. **Right Stage — Prioritized CapCut Fix Queue (`FixQueue.tsx`):**
   - Category filter tabs (`All`, `Critical & High`, `Hygiene & UI`, `Pacing & Audio`, `Cognitive & Hook`), severity badges, `MM:SS:FF -> MM:SS:FF` badges, tactile `#EFECE4` `CAPCUT FIX` recipe inset with 1-click Copy, and click-to-seek (`<50ms`) + timeline span highlight + collapsible Recommended CapCut Export Settings box.
5. **Bottom Dock — Synchronized 4-Track `<canvas>` Flight Oscilloscope (`FlightOscilloscope.tsx`):**
   - High-DPI parchment dual-canvas displaying: (1) Retention Risk curve (`#D97757`) + narrative pivot diamonds, (2) Cognitive Load $CLI_t$ heat bars, (3) Subject Motion (`#3D7A5A`) vs Camera Shake (`#B83A3A`) + Shot Cut ticks, (4) Audio RMS waveform + Dead-Air (`#B83A3A`) & Dramatic Micro-Pause (`#3D7A5A`) spans, with pointer click/drag scrubbing and `0–3s Hook Gate` shading.
6. **Production Build & End-to-End Verification (`tests/test_phase4_bundle.py`):**
   - Run `npm run build` producing `frontend/dist/index.html` and hashed local assets.
   - Add automated pytest check verifying `GET /` on FastAPI returns `200 OK` with `frontend/dist/index.html`, zero external `http://`/`https://` font/script URLs exist anywhere in `frontend/dist/`, and server RSS stays well within budget.

### DEFINITION OF DONE
Do not stop until `npm run build` succeeds cleanly, `pytest tests/ -v` passes 100% across all test files, and a live smoke check of `pulsescope ui --no-browser` confirms `http://127.0.0.1:8420` serves both the compiled Anthropic-styled SPA and `/api/health` cleanly within memory budget.
```
