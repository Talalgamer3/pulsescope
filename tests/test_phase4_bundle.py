"""Phase 4 Validation Gate: Offline Zero-CDN Bundle, Static SPA Mount & RSS Budget."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pulsescope.api.server import create_app

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

_BANNED_CDN_PATTERNS = (
    re.compile(r"https?://fonts\.googleapis\.com", re.IGNORECASE),
    re.compile(r"https?://fonts\.gstatic\.com", re.IGNORECASE),
    re.compile(r"https?://cdn\.jsdelivr\.net", re.IGNORECASE),
    re.compile(r"https?://unpkg\.com", re.IGNORECASE),
    re.compile(r"https?://cdnjs\.cloudflare\.com", re.IGNORECASE),
    re.compile(r"https?://cdn\.tailwindcss\.com", re.IGNORECASE),
    re.compile(r'<script[^>]+src=["\']https?://', re.IGNORECASE),
    re.compile(r'<link[^>]+href=["\']https?://', re.IGNORECASE),
)

_FORBIDDEN_LEAK_PATTERNS = (
    re.compile(r"SEAT 1 — PLATFORM RANKING"),
    re.compile(r"SEAT 2 — SENIOR BROADCAST"),
    re.compile(r"SEAT 3 — 11 PM DOOMSCROLLER"),
    re.compile(r"HARD ENGINEERING RULE \(NON-NEGOTIABLE\)"),
    re.compile(r"generativelanguage\.googleapis\.com"),
)


def test_frontend_dist_exists_and_contains_zero_external_cdn_requests() -> None:
    index_html = FRONTEND_DIST / "index.html"
    assert index_html.is_file(), "frontend/dist/index.html missing — run `npm run build` inside frontend/."

    assets = list((FRONTEND_DIST / "assets").glob("*")) if (FRONTEND_DIST / "assets").is_dir() else []
    assert any(p.suffix == ".js" for p in assets), "Missing built JS bundle under frontend/dist/assets/"
    assert any(p.suffix == ".css" for p in assets), "Missing built CSS bundle under frontend/dist/assets/"

    # Scan every HTML, JS, and CSS output file for external font/CDN URLs & hidden skill leaks
    for file_path in [index_html, *assets]:
        if file_path.suffix not in (".html", ".js", ".css"):
            continue
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        for pat in _BANNED_CDN_PATTERNS:
            match = pat.search(content)
            assert match is None, (
                f"OFFLINE VIOLATION: External CDN/font URL {match.group(0)!r} found in {file_path}"
            )
        for leak_pat in _FORBIDDEN_LEAK_PATTERNS:
            leak = leak_pat.search(content)
            assert leak is None, (
                f"SECURITY VIOLATION: Hidden backend skill/SDK string {leak.group(0)!r} leaked into {file_path}"
            )

    # Confirm Claude / Anthropic DESIGN.md warm editorial palette tokens are present in compiled CSS
    css_blob = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in assets
        if p.suffix == ".css"
    ).lower()
    assert "#faf9f5" in css_blob, "Warm Cream canvas token #FAF9F5 missing from built CSS"
    assert "#efe9de" in css_blob, "Cream feature-card token #EFE9DE missing from built CSS"
    assert "#181715" in css_blob, "Dark product-mockup token #181715 missing from built CSS"
    assert ("#cc785c" in css_blob or "#d97757" in css_blob), "Anthropic Coral/Terracotta token missing from built CSS"


def test_fastapi_serves_built_spa_and_health_within_rss_budget() -> None:
    app = create_app(frontend_dist_dir=FRONTEND_DIST)
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        h_data = health.json()
        assert h_data["status"] == "ok"
        assert h_data["frontend_built"] is True
        assert h_data["rss_mb"] <= 300.0

        root = client.get("/")
        assert root.status_code == 200
        assert "PulseScope" in root.text
        assert "/assets/" in root.text, "Root served placeholder instead of built Vite SPA!"

        # Verify at least one built JS asset serves with 200 OK
        js_match = re.search(r'src="(/assets/[^"]+\.js)"', root.text)
        assert js_match is not None, "Could not find built script tag in index.html"
        asset_res = client.get(js_match.group(1))
        assert asset_res.status_code == 200
        assert len(asset_res.content) > 10_000
