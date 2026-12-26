"""Bounded LRU job store, sequential Semaphore(1) runner, and SSE pub/sub hub."""

from __future__ import annotations

import asyncio
import gc
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pulsescope.api.ai_council import CouncilAuditResult
from pulsescope.phase2.archetype_fusion import represet_flight_report
from pulsescope.phase2.pipeline import run_flight_analysis
from pulsescope.schemas.common import PlatformPreset
from pulsescope.schemas.phase2_models import FlightReportJSON

JobStatus = Literal["queued", "running", "completed", "failed"]
JobSource = Literal["upload", "local", "folder_watch", "represet"]


@dataclass
class JobRecord:
    job_id: str
    filename: str
    video_path: Path
    preset: PlatformPreset
    source: JobSource
    is_temp_upload: bool = False
    status: JobStatus = "queued"
    progress_pct: int = 0
    stage: str = "queued"
    stage_message: str = "Queued for offline flight simulation..."
    created_at: float = field(default_factory=time.time)
    report: FlightReportJSON | None = None
    ai_council: CouncilAuditResult | None = None
    error: str | None = None

    def summary_dict(self) -> dict[str, Any]:
        clearances: dict[str, Any] | None = None
        archetype: str | None = None
        if self.report is not None:
            archetype = self.report.content_archetype
            clearances = {
                "hygiene": {
                    "status": self.report.hygiene_clearance.status,
                    "score": self.report.hygiene_clearance.score,
                },
                "cohort": {
                    "status": self.report.cohort_clearance.status,
                    "score": self.report.cohort_clearance.score,
                },
                "retention": {
                    "status": self.report.retention_clearance.status,
                    "score": self.report.retention_clearance.score,
                },
            }
        return {
            "job_id": self.job_id,
            "filename": self.filename,
            "preset": self.preset,
            "source": self.source,
            "status": self.status,
            "progress_pct": self.progress_pct,
            "stage": self.stage,
            "stage_message": self.stage_message,
            "created_at": round(self.created_at, 3),
            "archetype": archetype,
            "clearances": clearances,
            "error": self.error,
        }


class JobStore:
    """Memory-bounded sequential analysis manager (`max_jobs=15`, `workers=1`)."""

    def __init__(self, max_jobs: int = 15) -> None:
        self.max_jobs = max(1, max_jobs)
        self._jobs: OrderedDict[str, JobRecord] = OrderedDict()
        self._semaphore = asyncio.Semaphore(1)
        self._tasks: set[asyncio.Task[Any]] = set()
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self.active_job_id: str | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        """Bind active ASGI event loop for thread-safe job scheduling."""
        self._loop = loop or asyncio.get_running_loop()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        msg = {"event": event_type, "data": payload}
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass

    def list_summaries(self) -> list[dict[str, Any]]:
        return [rec.summary_dict() for rec in reversed(self._jobs.values())]

    def get(self, job_id: str) -> JobRecord | None:
        return self._jobs.get(job_id)

    def _evict_if_needed(self) -> None:
        while len(self._jobs) > self.max_jobs:
            oldest_id, oldest = next(iter(self._jobs.items()))
            if oldest.status in ("queued", "running"):
                break
            self._jobs.pop(oldest_id, None)
            if oldest.is_temp_upload:
                # Never unlink a shared temp file while another job (e.g., represet) still references it!
                still_referenced = any(
                    rec.video_path == oldest.video_path for rec in self._jobs.values()
                )
                if not still_referenced:
                    try:
                        oldest.video_path.unlink(missing_ok=True)
                    except OSError:
                        pass

    def represet_instant(
        self,
        existing: JobRecord,
        preset: PlatformPreset,
    ) -> JobRecord:
        """Instantly (<15ms) re-evaluate platform safe zones from cached OCR/face boxes without re-decoding."""
        if existing.report is None:
            return self.enqueue_analysis(
                video_path=existing.video_path,
                filename=existing.filename,
                preset=preset,
                source="represet",
                is_temp_upload=existing.is_temp_upload,
            )

        updated_report = represet_flight_report(existing.report, preset)
        job_id = uuid.uuid4().hex[:12]
        record = JobRecord(
            job_id=job_id,
            filename=existing.filename,
            video_path=existing.video_path,
            preset=preset,
            source="represet",
            is_temp_upload=existing.is_temp_upload,
            status="completed",
            progress_pct=100,
            stage="complete",
            stage_message="Platform view updated instantly.",
            report=updated_report,
            ai_council=existing.ai_council,
        )
        self._jobs[job_id] = record
        self._evict_if_needed()
        self.broadcast(
            "job_completed",
            {
                **record.summary_dict(),
                "media_url": f"/api/media/{record.job_id}",
            },
        )
        return record

    def enqueue_analysis(
        self,
        video_path: Path,
        filename: str,
        preset: PlatformPreset = "universal_capcut",
        source: JobSource = "local",
        is_temp_upload: bool = False,
    ) -> JobRecord:
        job_id = uuid.uuid4().hex[:12]
        record = JobRecord(
            job_id=job_id,
            filename=filename,
            video_path=video_path.resolve(),
            preset=preset,
            source=source,
            is_temp_upload=is_temp_upload,
        )
        self._jobs[job_id] = record
        self._evict_if_needed()

        self.broadcast("job_queued", record.summary_dict())

        def _spawn(target_loop: asyncio.AbstractEventLoop) -> None:
            task = target_loop.create_task(self._run_job(record, target_loop))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        try:
            running_loop = asyncio.get_running_loop()
            self._loop = running_loop
            _spawn(running_loop)
        except RuntimeError:
            if self._loop is None:
                raise
            target_loop = self._loop
            target_loop.call_soon_threadsafe(_spawn, target_loop)
        return record

    async def _run_job(self, record: JobRecord, loop: asyncio.AbstractEventLoop) -> None:
        async with self._semaphore:
            self.active_job_id = record.job_id
            record.status = "running"
            record.progress_pct = 5
            record.stage = "starting"
            record.stage_message = "Initializing sequential offline flight simulation..."
            self.broadcast(
                "job_progress",
                {
                    "job_id": record.job_id,
                    "filename": record.filename,
                    "stage": record.stage,
                    "progress_pct": record.progress_pct,
                    "message": record.stage_message,
                },
            )

            def _on_progress(stage: str, pct: int, message: str) -> None:
                def _apply() -> None:
                    record.stage = stage
                    record.progress_pct = pct
                    record.stage_message = message
                    self.broadcast(
                        "job_progress",
                        {
                            "job_id": record.job_id,
                            "filename": record.filename,
                            "stage": stage,
                            "progress_pct": pct,
                            "message": message,
                        },
                    )

                loop.call_soon_threadsafe(_apply)

            try:
                report, _ = await asyncio.to_thread(
                    run_flight_analysis,
                    record.video_path,
                    record.preset,
                    None,
                    progress_callback=_on_progress,
                    display_filename=record.filename,
                )
                record.report = report
                record.status = "completed"
                record.progress_pct = 100
                record.stage = "complete"
                record.stage_message = "Flight report ready."
                self.broadcast(
                    "job_completed",
                    {
                        **record.summary_dict(),
                        "media_url": f"/api/media/{record.job_id}",
                    },
                )
            except Exception as exc:
                record.status = "failed"
                record.stage = "failed"
                record.error = str(exc)
                record.stage_message = f"Analysis failed: {exc}"
                self.broadcast(
                    "job_failed",
                    {
                        "job_id": record.job_id,
                        "filename": record.filename,
                        "error": str(exc),
                    },
                )
            finally:
                self.active_job_id = None
                gc.collect()

    async def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

        for rec in list(self._jobs.values()):
            if rec.is_temp_upload:
                try:
                    rec.video_path.unlink(missing_ok=True)
                except OSError:
                    pass
        self._jobs.clear()
        self._subscribers.clear()
        gc.collect()
