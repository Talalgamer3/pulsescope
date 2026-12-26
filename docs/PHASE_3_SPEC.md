# Phase 3 Technical Specification: Single-Process FastAPI Server, Non-Speech Fix & Folder Watcher

- **Module Namespace:** `pulsescope.api` + `pulsescope.cli` (`ui` command)
- **Target Schedule:** Days 7–9
- **Runtime Mode:** 100% Offline, Single Local Process (`http://127.0.0.1:8420`), `Peak Combined RSS <= 600 MB`
- **Host Hardware Target:** Intel Celeron 5205U (2C/2T, SSE4.2, no AVX2, `3.77 GB` RAM, Windows Smart App Control ON)

---

## 1. Engine Bugfix from Real-Video Field Testing (Mandatory First Step)

### 1.1 Root Cause Observed on Real Music/B-Roll Videos
On non-speech / music-only edits (e.g., `Hand_plugging_device_in_car_f3410f08.mp4`, where `asr.is_speech_driven == False` and `speech_coverage_ratio < 0.12`), Layer 1B (`audio_hygiene.py`) runs *before* ASR and flags `VOCAL_DROWNED_BY_BGM` (`HIGH`, `-15` hygiene score penalty) because music energy outside `300–3400 Hz` exceeds the speech band.

### 1.2 Exact Fix Specification
1. **`src/pulsescope/schemas/phase2_models.py` (`ASRReport`):**
   - Add convenience property `is_non_speech -> bool` returning `(not self.is_speech_driven) or (self.speech_coverage_ratio < 0.12)` while preserving full backwards compatibility with `is_speech_driven`.
2. **`src/pulsescope/phase2/archetype_fusion.py` (`fuse_flight_report`):**
   - When `layer3.asr.is_non_speech` is `True` (i.e. `(not layer3.asr.is_speech_driven) or (layer3.asr.speech_coverage_ratio < 0.12)`):
     1. Strip any `DiagnosticEvent` with `code == "VOCAL_DROWNED_BY_BGM"` from `merged_diags`.
     2. **Recompute Layer 1 Hygiene Clearance & Score** from the surviving `layer1_hygiene` diagnostics in `merged_diags` using `_score_layer1(merged_diags)` from `pulsescope.phase1.pipeline`!
     3. Update both `updated_layer1 = phase1.layer1_hygiene.model_copy(update={"status": l1_status, "score": l1_score})` and `hygiene_clearance` so a clean music-only B-roll edit receives `PASS (100/100)` instead of a stale `-15` penalty!
3. **Stage Progress Callback Hook (`src/pulsescope/phase2/pipeline.py`):**
   - Add optional `progress_callback: Callable[[str, int, str], None] | None = None` parameter to `run_flight_analysis(...)` and `run_phase1(...)` emitting `(stage_key, progress_pct, human_label)`:
     - `("stream_hygiene", 10, "Inspecting container, framerate & color space...")`
     - `("audio_hygiene", 25, "Measuring EBU R128 loudness & true peak...")`
     - `("safezone_ocr", 50, "Scanning 2fps CapCut safe zones & captions...")`
     - `("sensory_oscilloscope", 72, "Tracking 10fps optical flow, cuts & dead air...")`
     - `("offline_asr", 86, "Running offline speech timing...")`
     - `("cognitive_fusion", 96, "Computing prosody, CLI & narrative arcs...")`
     - `("complete", 100, "Flight report ready.")`

---

## 2. Single-Process Local Architecture (`http://127.0.0.1:8420`)

Running a separate Node/Vite dev server alongside Python wastes `350+ MB` RAM on a `3.77 GB` machine. Instead, Vite builds once into `frontend/dist/`, and **one single `uvicorn` FastAPI process (`workers=1`)** serves API + SSE + HTTP Range Video + Static UI:

```text
pulsescope/
├── src/pulsescope/
│   ├── api/
│   │   ├── __init__.py
│   │   ├── job_store.py        # Bounded LRU in-memory state (max 15 jobs) + asyncio.Lock queue
│   │   ├── media_range.py      # RFC 7233 HTTP 206 Partial Content byte-range video streamer
│   │   ├── folder_watcher.py   # Pure-Python 2s os.scandir CapCut export folder watcher
│   │   └── server.py           # FastAPI app, REST/SSE routes, static frontend/dist mount
│   └── cli.py                  # Adds `pulsescope ui --port 8420 --watch <dir> --no-browser`
└── tests/
    └── test_phase3_api.py      # Offline TestClient suite: non-speech fix, SSE, 206 range, CSV, watcher
```

### 2.1 Memory & Concurrency Guardrails (`job_store.py`)
- **Single-Worker Execution Lock:** Wrap `run_flight_analysis` execution inside a single `asyncio.Semaphore(1)` + `asyncio.to_thread(...)` so simultaneous UI uploads and folder-watcher detections execute strictly sequentially (`Peak Server RSS <= 250 MB`), never spawning parallel FFmpeg/OCR jobs.
- **Bounded Job Retention:** Keep at most `15` completed `JobRecord` entries in memory (evicting oldest temp uploaded files automatically on overflow and on server shutdown) + run `gc.collect()` after every completed job.
- **Streamed Multipart Upload:** Stream uploaded `.mp4`/`.mov` chunks in `1 MB` blocks to `tempfile` (`max 250 MB` limit) — **never** call `await upload_file.read()` on the whole video buffer.

### 2.2 API Contract (`src/pulsescope/api/server.py`)

| Method & Route | Purpose | Request / Query | Response |
| :--- | :--- | :--- | :--- |
| `GET /api/health` | Liveness, RSS telemetry & watcher state | — | `{ "status": "ok", "rss_mb": 74.2, "watch_dir": "...", "active_job_id": null }` |
| `POST /api/analyze/upload` | Upload `.mp4`/`.mov` via drag-and-drop | `multipart/form-data`: `file`, `preset` (`universal_capcut` default) | `202 Accepted`: `{ "job_id": "...", "status": "queued", "filename": "..." }` |
| `POST /api/analyze/local` | Analyze local path in-place (zero file copy) | JSON: `{ "file_path": "C:\\...\\clip.mp4", "preset": "universal_capcut" }` | `202 Accepted`: `{ "job_id": "...", "status": "queued", "filename": "..." }` |
| `POST /api/jobs/{job_id}/represet` | Switch safe-zone preset (`tiktok` / `reels` / `shorts` / `universal_capcut`) | JSON: `{ "preset": "tiktok" }` | Re-evaluates safe-zone preset or triggers fast re-run, returning new/updated `job_id`. |
| `GET /api/jobs` | Recent analyzed videos list (for header switcher & watcher history) | — | Array of compact summaries `{ job_id, filename, status, created_at, clearances, source }`. |
| `GET /api/jobs/{job_id}` | Full `FlightReportJSON` + media URL | — | `{ "job_id": "...", "status": "completed", "media_url": "/api/media/{job_id}", "report": FlightReportJSON }` |
| `GET /api/events` | Global Server-Sent Events (SSE) stream | — | Streams `job_progress`, `job_completed`, `job_failed`, and `watch_detected` JSON events in real time. |
| `GET /api/media/{job_id}` | Smooth `60fps` HTML5 `<video>` scrubbing | `Range: bytes=start-end` header | `206 Partial Content` (`Accept-Ranges: bytes`, `64 KB` chunk generator, `video/mp4` or `video/quicktime`). |
| `GET /api/jobs/{job_id}/export/csv` | Download `CapCut_Timeline_Markers.csv` | — | `text/csv` attachment (`Content-Disposition: attachment; filename="<stem>_CapCut_Markers.csv"`). |
| `GET /api/jobs/{job_id}/export/md` | Download `CapCut_Flight_Sheet.md` | — | `text/markdown` attachment (`Content-Disposition: attachment; filename="<stem>_CapCut_Flight_Sheet.md"`). |
| `GET /*` | Built React SPA (`frontend/dist`) | — | Static assets + `index.html` SPA fallback (or clean placeholder HTML instructions if `dist/` not built yet). |

### 2.3 CapCut Folder Watch Mode (`folder_watcher.py`)
- Activated via `pulsescope ui --watch "C:\Users\...\CapCut Exports"` (or runtime `POST /api/watch` setting a local folder path).
- **Zero Native Watcher DLLs:** Uses an async `2.0s` `os.scandir()` loop (100% Python stdlib — immune to Windows Smart App Control).
- **Export Completion Stability Gate (Prevents `moov atom not found`):**
  1. Ignores existing files present when watcher started (only triggers on newly created or newly modified `.mp4`/`.mov` files).
  2. Tracks candidate file `(size_bytes, mtime_ns)`. Requires `size_bytes > 1024` AND **two consecutive `2.0s` polls with identical `(size_bytes, mtime_ns)`**, AND verifies the file can be opened cleanly in read-binary mode without Windows sharing violation (`PermissionError`).
  3. Enqueues the finished CapCut export automatically with `source="folder_watch"` and emits SSE `watch_detected` -> `job_progress` -> `job_completed` so the open browser tab automatically transitions to the newly exported edit!

### 2.4 CLI Entrypoint (`pulsescope ui`)
Extend `src/pulsescope/cli.py`:
```powershell
pulsescope ui [--host 127.0.0.1] [--port 8420] [--watch PATH] [--preset universal_capcut] [--no-browser]
```
- Binds strictly to `127.0.0.1` by default (local-only security).
- Uses `threading.Timer(0.8, lambda: webbrowser.open("http://127.0.0.1:8420"))` unless `--no-browser` is passed.
- Adds `fastapi>=0.111,<1.0`, `uvicorn>=0.30,<1.0`, `python-multipart>=0.0.9,<1.0`, and `httpx>=0.27,<1.0` (dev test client) to `pyproject.toml` (all pure-Python wheels — zero AVX2 or Smart App Control hazards!).
