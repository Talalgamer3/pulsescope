"""RFC 7233 HTTP 206 Partial Content byte-range streamer for smooth 60fps video scrubbing."""

from __future__ import annotations

import mimetypes
import re
from collections.abc import Iterator
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import Response, StreamingResponse

CHUNK_SIZE_BYTES = 64 * 1024  # 64 KB chunks for low-RAM smooth scrubbing
_RE_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _guess_media_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".mp4":
        return "video/mp4"
    if ext == ".mov":
        return "video/quicktime"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _iter_file_range(path: Path, start: int, end: int) -> Iterator[bytes]:
    remaining = end - start + 1
    with path.open("rb") as fh:
        fh.seek(start)
        while remaining > 0:
            chunk = fh.read(min(CHUNK_SIZE_BYTES, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def build_range_media_response(video_path: Path, request: Request) -> Response:
    """Serve a local video file with full HTTP 206 Partial Content byte-range support."""
    if not video_path.is_file():
        raise HTTPException(status_code=404, detail="Media file no longer exists on disk.")

    file_size = video_path.stat().st_size
    if file_size <= 0:
        raise HTTPException(status_code=404, detail="Media file is empty.")

    media_type = _guess_media_type(video_path)
    range_header = request.headers.get("range")

    if not range_header:
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
            "Cache-Control": "private, max-age=3600",
        }
        return StreamingResponse(
            _iter_file_range(video_path, 0, file_size - 1),
            status_code=200,
            media_type=media_type,
            headers=headers,
        )

    match = _RE_RANGE.match(range_header.strip().lower())
    if not match:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

    start_s, end_s = match.group(1), match.group(2)
    if start_s == "" and end_s == "":
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

    if start_s == "":
        # Suffix range: bytes=-N
        suffix_len = int(end_s)
        if suffix_len <= 0:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})
        start = max(0, file_size - suffix_len)
        end = file_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else (file_size - 1)

    if start >= file_size or end < start:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

    end = min(end, file_size - 1)
    content_length = end - start + 1
    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Cache-Control": "private, max-age=3600",
    }
    return StreamingResponse(
        _iter_file_range(video_path, start, end),
        status_code=206,
        media_type=media_type,
        headers=headers,
    )
