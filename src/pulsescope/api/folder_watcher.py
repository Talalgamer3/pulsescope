"""Pure-Python CapCut export folder watcher with moov-atom stability gating."""

from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path

from pulsescope.api.job_store import JobRecord, JobStore
from pulsescope.schemas.common import PlatformPreset

SUPPORTED_VIDEO_EXTS = frozenset({".mp4", ".mov"})
MIN_VIDEO_BYTES = 1024


class CapCutFolderWatcher:
    """Zero-DLL `os.scandir()` watcher safe under Windows Smart App Control.

    Prevents `moov atom not found` race conditions while CapCut Desktop writes an export
    by requiring `stability_polls` consecutive identical `(st_size, st_mtime_ns)` polls
    and a clean non-locked binary read check before enqueueing analysis.
    """

    def __init__(
        self,
        job_store: JobStore,
        watch_dir: Path | None = None,
        preset: PlatformPreset = "universal_capcut",
        poll_interval_sec: float = 2.0,
        stability_polls: int = 2,
    ) -> None:
        self.job_store = job_store
        self.preset: PlatformPreset = preset
        self.poll_interval_sec = max(0.05, float(poll_interval_sec))
        self.stability_polls = max(2, int(stability_polls))
        self.watch_dir: Path | None = None

        self._processed: dict[Path, tuple[int, int]] = {}
        self._pending: dict[Path, tuple[tuple[int, int], int]] = {}
        self._task: asyncio.Task[None] | None = None
        self._running = False

        if watch_dir is not None:
            self.set_watch_dir(watch_dir)

    def _snapshot_existing(self, directory: Path) -> None:
        self._processed.clear()
        self._pending.clear()
        try:
            with os.scandir(directory) as it:
                for entry in it:
                    if not entry.is_file():
                        continue
                    p = Path(entry.path).resolve()
                    if p.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
                        continue
                    try:
                        st = entry.stat()
                        self._processed[p] = (st.st_size, st.st_mtime_ns)
                    except OSError:
                        pass
        except OSError:
            pass

    def set_watch_dir(
        self,
        watch_dir: Path | None,
        preset: PlatformPreset | None = None,
    ) -> Path | None:
        if preset is not None:
            self.preset = preset
        if watch_dir is None:
            self.watch_dir = None
            self._processed.clear()
            self._pending.clear()
            return None
        resolved = watch_dir.expanduser().resolve()
        if not resolved.is_dir():
            raise FileNotFoundError(f"Watch directory does not exist: {resolved}")
        self.watch_dir = resolved
        self._snapshot_existing(resolved)
        return resolved

    @staticmethod
    def _is_readable_unlocked(path: Path) -> bool:
        try:
            with path.open("rb") as fh:
                chunk = fh.read(16)
                return len(chunk) > 0
        except OSError:
            return False

    def poll_once(self) -> list[JobRecord]:
        """Run one scan cycle; enqueue newly stabilized CapCut exports."""
        if self.watch_dir is None or not self.watch_dir.is_dir():
            return []

        enqueued: list[JobRecord] = []
        seen_paths: set[Path] = set()

        try:
            entries = list(os.scandir(self.watch_dir))
        except OSError:
            return []

        for entry in entries:
            if not entry.is_file():
                continue
            path = Path(entry.path).resolve()
            if path.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
                continue
            seen_paths.add(path)

            try:
                st = entry.stat()
            except OSError:
                continue

            if st.st_size <= MIN_VIDEO_BYTES:
                self._pending.pop(path, None)
                continue

            sig = (st.st_size, st.st_mtime_ns)
            if self._processed.get(path) == sig:
                self._pending.pop(path, None)
                continue

            prev = self._pending.get(path)
            if prev is not None and prev[0] == sig:
                count = prev[1] + 1
            else:
                count = 1
            self._pending[path] = (sig, count)

            if count >= self.stability_polls and self._is_readable_unlocked(path):
                self._processed[path] = sig
                self._pending.pop(path, None)
                self.job_store.broadcast(
                    "watch_detected",
                    {
                        "filename": path.name,
                        "file_path": str(path),
                        "preset": self.preset,
                    },
                )
                rec = self.job_store.enqueue_analysis(
                    video_path=path,
                    filename=path.name,
                    preset=self.preset,
                    source="folder_watch",
                    is_temp_upload=False,
                )
                enqueued.append(rec)

        # Clean pending entries for vanished temporary files
        for stale in list(self._pending.keys()):
            if stale not in seen_paths:
                self._pending.pop(stale, None)

        return enqueued

    async def _loop(self) -> None:
        while self._running:
            try:
                if self.watch_dir is not None:
                    self.poll_once()
            except Exception:
                pass
            await asyncio.sleep(self.poll_interval_sec)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
