"""Single-process FastAPI server exposing PulseScope API, SSE, HTTP 206 media & SPA."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import tempfile
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from pulsescope.api.ai_council import CouncilAuditResult, CouncilRequest, run_ai_council
from pulsescope.api.folder_watcher import SUPPORTED_VIDEO_EXTS, CapCutFolderWatcher
from pulsescope.api.job_store import JobStore
from pulsescope.api.media_range import build_range_media_response
from pulsescope.config import PROJECT_ROOT, configure_low_ram_threads
from pulsescope.phase2.capcut_exporter import render_capcut_flight_sheet_md
from pulsescope.schemas.common import PlatformPreset
from pulsescope.utils.ffmpeg_runner import get_process_rss_mb

MAX_UPLOAD_BYTES = 250 * 1024 * 1024  # 250 MB prototype cap
UPLOAD_CHUNK_BYTES = 1024 * 1024      # 1 MB streamed chunks

_PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>PulseScope — Offline Flight Simulator</title>
  <style>
    body { margin: 0; font-family: 'Segoe UI', system-ui, sans-serif; background: #FAF9F5; color: #191918;
           display: grid; place-items: center; min-height: 100vh; padding: 24px; }
    .card { max-width: 580px; background: #F3F1EC; border: 1px solid #E5E2D9; border-radius: 12px; padding: 28px 32px; }
    h1 { font-family: Georgia, Cambria, serif; font-weight: 500; margin: 0 0 8px; font-size: 26px; }
    p { color: #5C5952; line-height: 1.55; font-size: 14px; margin: 10px 0; }
    code { font-family: Consolas, monospace; background: #EFECE4; padding: 2px 6px; border-radius: 4px; color: #191918; }
    .badge { display: inline-block; background: #E8F2EC; color: #3D7A5A; font-family: Consolas, monospace;
             font-size: 12px; font-weight: 600; padding: 3px 8px; border-radius: 999px; margin-bottom: 12px; }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">OFFLINE API READY</div>
    <h1>PulseScope</h1>
    <p>The single-process 100% offline FastAPI backend is running on <code>127.0.0.1</code>.</p>
    <p>Build the Phase 4 editorial HUD with <code>cd frontend &amp;&amp; npm run build</code> to mount the Studio UI automatically at <code>/</code>.</p>
    <p>Health check: <code>GET /api/health</code></p>
  </div>
</body>
</html>
"""


class LocalAnalyzeRequest(BaseModel):
    file_path: str
    preset: PlatformPreset = "universal_capcut"


class RePresetRequest(BaseModel):
    preset: PlatformPreset


class WatchConfigRequest(BaseModel):
    watch_dir: str | None = None
    preset: PlatformPreset = "universal_capcut"


def _render_markers_csv_text(report: Any) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "marker_index",
            "capcut_tc_in",
            "capcut_tc_out",
            "severity",
            "layer",
            "code",
            "short_instruction",
        ]
    )
    for idx, ev in enumerate(report.diagnostics, start=1):
        writer.writerow(
            [
                idx,
                ev.capcut_tc_in,
                ev.capcut_tc_out,
                ev.severity,
                ev.layer,
                ev.code,
                f"{ev.title} — {ev.capcut_action_recipe}",
            ]
        )
    return buf.getvalue()


def _sweep_orphaned_upload_dirs() -> None:
    """Clean stale temp upload directories left behind by previous killed sessions."""
    tmp_root = Path(tempfile.gettempdir())
    for cand in tmp_root.glob("pulsescope_uploads_*"):
        if not cand.is_dir():
            continue
        try:
            for item in cand.glob("*"):
                item.unlink(missing_ok=True)
            cand.rmdir()
        except OSError:
            # Skip directories actively locked by another running process
            pass


def _find_sample_video() -> Path | None:
    """Locate a bundled local sample fixture for 1-click onboarding demo."""
    candidates = [
        PROJECT_ROOT / "tests" / "fixtures_phase2_corpus" / "winner_calm_capcut_hdr.mp4",
        PROJECT_ROOT / "tests" / "fixtures_phase1" / "fixture_occluded_caption_and_endslate.mp4",
        PROJECT_ROOT / "tests" / "fixtures_phase1" / "fixture_clean_capcut.mp4",
        PROJECT_ROOT / "tests" / "fixtures_phase1" / "fixture_bench_30s.mp4",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def create_app(
    watch_dir: Path | None = None,
    default_preset: PlatformPreset = "universal_capcut",
    frontend_dist_dir: Path | None = None,
    poll_interval_sec: float = 2.0,
) -> FastAPI:
    """Create isolated single-process FastAPI application for CLI and pytest."""
    configure_low_ram_threads()
    _sweep_orphaned_upload_dirs()
    dist_dir = (frontend_dist_dir or (PROJECT_ROOT / "frontend" / "dist")).resolve()
    upload_tmp_dir = Path(tempfile.mkdtemp(prefix="pulsescope_uploads_"))

    job_store = JobStore(max_jobs=15)
    watcher = CapCutFolderWatcher(
        job_store=job_store,
        watch_dir=watch_dir,
        preset=default_preset,
        poll_interval_sec=poll_interval_sec,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        job_store.bind_loop(asyncio.get_running_loop())
        await watcher.start()
        try:
            yield
        finally:
            await watcher.stop()
            await job_store.shutdown()
            try:
                for p in upload_tmp_dir.glob("*"):
                    p.unlink(missing_ok=True)
                upload_tmp_dir.rmdir()
            except OSError:
                pass

    app = FastAPI(
        title="PulseScope — Offline Pre-Publish Flight Simulator",
        version="0.3.0-offline",
        lifespan=lifespan,
    )
    app.state.job_store = job_store
    app.state.watcher = watcher
    app.state.dist_dir = dist_dir

    # Localhost-only CORS for safe offline Vite dev preview when authoring Phase 4
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:8420",
            "http://localhost:8420",
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "rss_mb": round(get_process_rss_mb(), 2),
            "watch_dir": str(watcher.watch_dir) if watcher.watch_dir else None,
            "watch_preset": watcher.preset,
            "active_job_id": job_store.active_job_id,
            "job_count": len(job_store.list_summaries()),
            "frontend_built": (dist_dir / "index.html").is_file(),
        }

    @app.post("/api/analyze/upload", status_code=202)
    async def api_analyze_upload(
        file: UploadFile = File(...),
        preset: PlatformPreset = Form("universal_capcut"),
    ) -> dict[str, Any]:
        orig_name = Path(file.filename or "upload.mp4").name
        ext = Path(orig_name).suffix.lower()
        if ext not in SUPPORTED_VIDEO_EXTS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file format '{ext}'. Please upload an .mp4 or .mov video.",
            )

        dest_path = upload_tmp_dir / f"{uuid.uuid4().hex[:10]}_{orig_name}"
        written = 0
        try:
            with dest_path.open("wb") as out_fh:
                while True:
                    chunk = await file.read(UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_UPLOAD_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail="Uploaded video exceeds the 250 MB offline prototype cap.",
                        )
                    out_fh.write(chunk)
        except HTTPException:
            dest_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            dest_path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"Failed to save upload: {exc}") from exc
        finally:
            await file.close()

        if written == 0:
            dest_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        rec = job_store.enqueue_analysis(
            video_path=dest_path,
            filename=orig_name,
            preset=preset,
            source="upload",
            is_temp_upload=True,
        )
        return {
            "job_id": rec.job_id,
            "status": rec.status,
            "filename": rec.filename,
            "preset": rec.preset,
        }

    @app.post("/api/analyze/local", status_code=202)
    async def api_analyze_local(body: LocalAnalyzeRequest) -> dict[str, Any]:
        target = Path(body.file_path).expanduser().resolve()
        if not target.is_file():
            raise HTTPException(status_code=404, detail=f"Local file not found: {target}")
        if target.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file extension '{target.suffix}'. Expected .mp4 or .mov.",
            )
        rec = job_store.enqueue_analysis(
            video_path=target,
            filename=target.name,
            preset=body.preset,
            source="local",
            is_temp_upload=False,
        )
        return {
            "job_id": rec.job_id,
            "status": rec.status,
            "filename": rec.filename,
            "preset": rec.preset,
        }

    @app.post("/api/analyze/sample", status_code=202)
    async def api_analyze_sample(body: RePresetRequest | None = None) -> dict[str, Any]:
        sample = _find_sample_video()
        if sample is None:
            raise HTTPException(
                status_code=404,
                detail="No sample fixture found on disk. Drop any local .mp4 or .mov video to begin.",
            )
        preset = body.preset if body is not None else default_preset
        rec = job_store.enqueue_analysis(
            video_path=sample,
            filename=sample.name,
            preset=preset,
            source="local",
            is_temp_upload=False,
        )
        return {
            "job_id": rec.job_id,
            "status": rec.status,
            "filename": rec.filename,
            "preset": rec.preset,
        }

    @app.post("/api/jobs/{job_id}/represet", status_code=202)
    async def api_represet_job(job_id: str, body: RePresetRequest) -> dict[str, Any]:
        existing = job_store.get(job_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
        if not existing.video_path.is_file():
            raise HTTPException(status_code=404, detail="Source video for this job is no longer available.")
        rec = job_store.represet_instant(existing, body.preset)
        return {
            "job_id": rec.job_id,
            "status": rec.status,
            "filename": rec.filename,
            "preset": rec.preset,
        }

    @app.post("/api/watch")
    async def api_configure_watch(body: WatchConfigRequest) -> dict[str, Any]:
        if body.watch_dir is None or not body.watch_dir.strip():
            watcher.set_watch_dir(None)
            return {"watch_dir": None, "preset": watcher.preset}
        try:
            resolved = watcher.set_watch_dir(Path(body.watch_dir), preset=body.preset)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"watch_dir": str(resolved), "preset": watcher.preset}

    @app.get("/api/jobs")
    async def api_list_jobs() -> list[dict[str, Any]]:
        return job_store.list_summaries()

    @app.get("/api/jobs/{job_id}")
    async def api_get_job(job_id: str) -> dict[str, Any]:
        rec = job_store.get(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
        return {
            **rec.summary_dict(),
            "media_url": f"/api/media/{rec.job_id}",
            "report": rec.report.model_dump() if rec.report is not None else None,
            "ai_council": rec.ai_council.model_dump() if rec.ai_council is not None else None,
        }

    @app.post("/api/jobs/{job_id}/ai-council")
    async def api_run_ai_council(
        job_id: str,
        body: CouncilRequest,
        x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
    ) -> dict[str, Any]:
        if not x_gemini_api_key or not x_gemini_api_key.strip():
            raise HTTPException(status_code=400, detail="Missing X-Gemini-Api-Key header.")

        rec = job_store.get(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
        if rec.status != "completed" or rec.report is None:
            raise HTTPException(
                status_code=409,
                detail="Deterministic Layer 1-4 analysis must complete before convening the AI Council.",
            )
        if not rec.video_path.is_file():
            raise HTTPException(status_code=404, detail="Source video for this job is no longer available.")

        loop = asyncio.get_running_loop()

        def _on_progress(stage_msg: str) -> None:
            loop.call_soon_threadsafe(
                job_store.broadcast,
                "ai_council_progress",
                {"job_id": job_id, "message": stage_msg},
            )

        try:
            result: CouncilAuditResult = await asyncio.to_thread(
                run_ai_council,
                api_key=x_gemini_api_key,
                video_path=rec.video_path,
                report=rec.report,
                request=body,
                on_progress=_on_progress,
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"AI Council failed: {exc}") from exc

        rec.ai_council = result
        return result.model_dump()

    @app.get("/api/events")
    async def api_events(request: Request) -> StreamingResponse:
        queue = job_store.subscribe()

        async def _stream() -> AsyncIterator[str]:
            try:
                hello = {
                    "watch_dir": str(watcher.watch_dir) if watcher.watch_dir else None,
                    "active_job_id": job_store.active_job_id,
                }
                yield f"event: hello\ndata: {json.dumps(hello)}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                        yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'])}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                job_store.unsubscribe(queue)

        return StreamingResponse(
            _stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/media/{job_id}")
    async def api_media(job_id: str, request: Request) -> Response:
        rec = job_store.get(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
        return build_range_media_response(rec.video_path, request)

    @app.get("/api/jobs/{job_id}/export/csv")
    async def api_export_csv(job_id: str) -> Response:
        rec = job_store.get(job_id)
        if rec is None or rec.report is None:
            raise HTTPException(status_code=404, detail=f"Completed report for '{job_id}' not found.")
        stem = Path(rec.filename).stem
        csv_text = _render_markers_csv_text(rec.report)
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}_CapCut_Markers.csv"'},
        )

    @app.get("/api/jobs/{job_id}/export/md")
    async def api_export_md(job_id: str) -> Response:
        rec = job_store.get(job_id)
        if rec is None or rec.report is None:
            raise HTTPException(status_code=404, detail=f"Completed report for '{job_id}' not found.")
        stem = Path(rec.filename).stem
        md_text = render_capcut_flight_sheet_md(rec.report)
        return Response(
            content=md_text,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{stem}_CapCut_Flight_Sheet.md"'},
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found.")

        index_html = dist_dir / "index.html"
        if not index_html.is_file():
            return HTMLResponse(content=_PLACEHOLDER_HTML, status_code=200)

        if full_path:
            candidate = (dist_dir / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(dist_dir):
                return FileResponse(candidate)

        return FileResponse(index_html)

    return app
