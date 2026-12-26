# Phase 4 Visual Design & Frontend Specification: Claude / Anthropic Warm Editorial Studio HUD

- **Frontend Root:** `frontend/` (Vite + React 18 + TypeScript, compiled to `frontend/dist/`)
- **Served By:** FastAPI static mount at `http://127.0.0.1:8420` (Zero runtime Node dev process in production use)
- **Aesthetic Mandate:** **Claude / Anthropic Warm Editorial Studio** — tactile parchment & cream surfaces, editorial serif display headers, tabular monospace `MM:SS:FF` CapCut timecodes, Terracotta (`#D97757`) precision accents, zero neon/cyberpunk dark-mode clutter, 100% offline assets.

---

## 1. Design Tokens & Offline Typography System (`frontend/src/styles/tokens.css`)

### 1.1 Strict 100% Offline Asset Rule
- **PROHIBITED:** `@import url('https://fonts.googleapis.com/...')`, external script/icon CDNs, Tailwind CDN scripts, or remote analytics.
- **Icons:** Bundled `lucide-react` (`1.5px` stroke width, warm charcoal/slate strokes) + inline custom SVGs.
- **Smart App Control Build Note:** Host runs Windows Smart App Control + non-AVX2 Celeron. Use standard `vite` + `@vitejs/plugin-react` (JS/Babel transform, NOT native `@vitejs/plugin-react-swc`). If `@rollup/rollup-win32-x64-msvc` or `@esbuild/win32-x64` triggers an OS policy or ISA error on this host, configure `@rollup/wasm-node` / `esbuild-wasm` fallback immediately so `npm run build` succeeds 100% inside signed `C:\Program Files\nodejs\node.exe`.

### 1.2 Color Palette (CSS Custom Properties)

```css
:root {
  /* Surfaces — Warm Parchment & Tactile Paper */
  --bg-canvas: #FAF9F5;            /* Main studio background */
  --bg-surface: #F3F1EC;           /* Cards, sidebar panels, control pills */
  --bg-surface-hover: #EAE6DD;     /* Subtle tactile hover */
  --bg-elevated: #FFFFFF;          /* Active fix card, video bezel, modal sheet */
  --bg-code-inset: #EFECE4;        /* CapCut step-by-step recipe inset */

  /* Hairlines & Elevation */
  --border-subtle: #E5E2D9;        /* Primary 1px architectural divider */
  --border-strong: #CFCBC0;        /* Hover / active input border */
  --shadow-card: 0 1px 2px rgba(25, 25, 24, 0.04), 0 4px 12px rgba(25, 25, 24, 0.03);

  /* Editorial Ink Hierarchy (WCAG AA >= 4.5:1 verified on #FAF9F5 / #F3F1EC) */
  --ink-primary: #191918;          /* Deep warm charcoal */
  --ink-secondary: #5C5952;        /* Muted slate body copy */
  --ink-tertiary: #8A867C;         /* Axis ticks, captions, helper hints */

  /* Brand & Oscilloscope Accents */
  --accent-terracotta: #D97757;       /* Primary CTA, playhead needle, retention risk curve */
  --accent-terracotta-hover: #C46344; /* Hover state */
  --accent-terracotta-soft: rgba(217, 119, 87, 0.13);

  /* Semantic Clearance & Diagnostic Tokens */
  --status-pass: #3D7A5A;          /* Sage Olive */
  --status-pass-bg: #E8F2EC;
  --status-warn: #B8791F;          /* Warm Ochre */
  --status-warn-bg: #FBF2E1;
  --status-fail: #B83A3A;          /* Muted Brick */
  --status-fail-bg: #FAEAEA;
}
```

### 1.3 Typography Hierarchy
- **Display & Section Headings (`--font-serif`):** `'Newsreader', 'Georgia', 'Cambria', 'Times New Roman', serif` — warm editorial authority (`letter-spacing: -0.015em`, `font-weight: 500`).
- **UI Controls & CapCut Recipes (`--font-sans`):** `'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif` — clean, high-legibility (`13px–14px`, `line-height: 1.5`).
- **Timecodes, Metrics & Axes (`--font-mono`):** `'JetBrains Mono', 'Cascadia Mono', 'Consolas', monospace` with `font-variant-numeric: tabular-nums` — mandatory on every `MM:SS:FF` badge, LUFS/dBTP readout, and oscilloscope ruler.

---

## 2. Studio Layout & 5-Region Wireframe Blueprint

Desktop-first precision layout (`1280px`–`1920px`, graceful vertical stack below `1024px`):

```text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ [PulseScope] Pre-Publish Flight Simulator   [Drop / Open .MP4] [Watch: ON]               │
│ Safe-Zone: (Universal CapCut | TikTok | Reels | Shorts)   [Flight Sheet .md] [Export .csv]│
├───────────────────────────┬────────────────────────────┬─────────────────────────────────┤
│ INGEST & CAPCUT HYGIENE   │ 3S SEED COHORT CLARITY     │ RETENTION ARCHITECTURE          │
│ [PASS]  92 / 100          │ [PASS]  100 / 100          │ [PASS]  84 / 100                │
│ SDR Rec.709 · -14.2 LUFS  │ Topics: capcut, hdr, reels │ TALKING_HEAD_STORY · CLI 10.5   │
├───────────────────────────┴───────┬────────────────────┴─────────────────────────────────┤
│                                   │  PRIORITIZED CAPCUT FIX QUEUE  (All | Critical | UI) │
│      ┌─────────────────────┐      │  ┌────────────────────────────────────────────────┐  │
│      │  [Top UI Obstruction]│      │  │ [CRITICAL]  00:01:12 -> 00:02:00   [Seek ->]   │  │
│      │                     │      │  │ SAFEZONE_CAPTION_OCCLUSION                     │  │
│      │   9:16 VIDEO STAGE  │      │  │ Caption "3 SECRETS" 42% covered by bottom UI.  │  │
│      │   + SVG SAFE-ZONE   │      │  │ ┌─ CapCut Recipe ────────────────────────────┐ │  │
│      │   + LIVE OCR BOXES  │      │  │ │ Text -> Basic -> Apply to all -> Pos Y -420│ │  │
│      │                     │      │  │ └────────────────────────────────────────────┘ │  │
│      │ [Bottom Caption Box]│      │  └────────────────────────────────────────────────┘  │
│      └─────────────────────┘      │  ┌────────────────────────────────────────────────┐  │
│   [> Play] 00:01:14 [-1f][+1f]    │  │ [HIGH]      00:00:00 -> 00:12:00   [Seek ->]   │  │
│   [x] Show Platform UI Chrome     │  │ AUDIO_TOO_QUIET (-23.6 LUFS vs -14.0 target)   │  │
├───────────────────────────────────┴──┴───────────────────────────────────────────────────┘
│  SYNCHRONIZED 4-TRACK FLIGHT OSCILLOSCOPE (<canvas> @ 60fps rAF, Click/Drag Scrub)       │
│  00:00:00           00:03:00 (Hook Gate)        00:06:00           00:09:00     00:12:00 │
│  1. Retention Risk  ~~~~/\~~~~~~~~~~~~~~~~~~~~~~~~~/\~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~ │
│  2. Cognitive CLI   ▄▄▄███▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄██▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄ │
│  3. Motion & Cuts   ──|──────|─────────|───────────|──────────|───────────────────────── │
│  4. Audio & Silences ▇▆█▇▆▅▆▇█▆▅▁▁▁▆▇█▇▆▅▆▇█▇▆▅▆▇█▇▆▅▆▇█▇▆▅▆▇█▇▆▅▆▇█▇▆▅▆▇█▇▆▅▆▇█▇▆▅▆▇   │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Component-Level Interaction & Physics Specs

### 3.1 Top Editorial Header (`HeaderBar.tsx`)
- **Left:** Serif `PulseScope` (`20px`, `#191918`) + subtle pill badge `OFFLINE STUDIO` (`#EFECE4`, `11px` mono).
- **Center-Left:** Compact drag-and-drop / file-upload trigger (`Open CapCut Export (.mp4 / .mov)`) + Recent Jobs dropdown (switches instantly among analyzed edits in the session, including auto-ingested `--watch` exports with a subtle pulsing Sage dot when Folder Watch is active).
- **Center-Right:** Segmented Safe-Zone Switcher (`Universal CapCut`, `TikTok`, `Reels`, `Shorts`). Changing preset **immediately updates the SVG Safe-Zone mask & live `ocr_timeline` collision highlights on the video stage in `0ms` client-side** using exact normalized coordinates from `config.py`, with an optional `"Re-score Report"` button if the user wants server-side clearance badges recalculated for that single platform.
- **Right:** Secondary cream button `Flight Sheet (.md)` + primary Anthropic Terracotta (`#D97757`) button `Export CapCut Markers (.csv)`.

### 3.2 Live Analysis Progress Banner (`AnalysisProgressBanner.tsx`)
- Subscribes to `GET /api/events` via native `EventSource`.
- While a video is analyzing, displays a calm, tactile editorial progress card (`Stage label` + smooth Terracotta progress bar `0% -> 100%` + elapsed timer) without blocking examination of a previously loaded report.

### 3.3 Three Orthogonal Clearances Strip (`ClearanceStrip.tsx`)
- 3 equal-width `#F3F1EC` cards (`border: 1px solid #E5E2D9`, `border-radius: 10px`, `padding: 14px 18px`):
  1. **Ingest & CapCut Hygiene** (`hygiene_clearance`)
  2. **3s Seed Cohort Clarity** (`cohort_clearance` — displays inferred 0–5s niche topic pills)
  3. **Retention Architecture** (`retention_clearance` — displays `content_archetype` pill + Hook/Prosody/Narrative subscores)
- Status pill colors: `PASS` (`#3D7A5A` on `#E8F2EC`), `WARN` (`#B8791F` on `#FBF2E1`), `FAIL` (`#B83A3A` on `#FAEAEA`). Never show a single "Virality Score" or "Predicted Views."

### 3.4 Left Stage — `9:16` Video Player + Interactive Safe-Zone SVG HUD (`VideoStage.tsx`)
- **Aspect-Locked Container:** Holds native `<video src={mediaUrl} preload="metadata" playsInline />` constrained cleanly to `9:16` (`aspect-ratio: 9 / 16`, max height `100%` of stage) so vertical coordinates map `1:1` with normalized `[0, 1]` bounding boxes (`viewBox="0 0 1080 1920"`).
- **Realistic Platform UI Chrome Overlay (`SafeZoneOverlay.tsx`):**
  - Renders translucent warm-charcoal danger zones outside the active preset's safe box:
    - `universal_capcut`: `X: [48.6, 928.8]`, `Y: [230.4, 1468.8]` (`[0.045..0.860, 0.120..0.765]`)
    - `tiktok`: `X: [48.6, 934.2]`, `Y: [182.4, 1516.8]` (`[0.045..0.865, 0.095..0.790]`)
    - `reels`: `X: [48.6, 945.0]`, `Y: [211.2, 1497.6]` (`[0.045..0.875, 0.110..0.780]`)
    - `shorts`: `X: [48.6, 928.8]`, `Y: [230.4, 1468.8]` (`[0.045..0.860, 0.120..0.765]`)
  - Draws subtle ghost silhouettes of right-rail engagement buttons (Avatar, Heart, Comment, Share, Bookmark) and bottom caption/music ticker bars so CapCut editors *visually see* why their subtitle is blocked!
  - **Live OCR Bounding Boxes:** Filters `report.layer1_hygiene.ocr_timeline` for observations within `±0.30s` of current playhead time. Renders crisp green (`#3D7A5A`) box if inside the active preset safe box, or pulsing Muted Brick (`#B83A3A` stroke + `22%` fill + `"OCCLUDED"` micro-tag) if `occluded_fraction > 0.10`.
- **Precision CapCut Transport Controls:**
  - `Play / Pause` (`Space` shortcut), live `MM:SS:FF` timecode readout (computed from `video.currentTime` and `report.input_meta.fps`), frame-step `-1f` (`[` or `ArrowLeft`, steps `-1 / fps` sec) and `+1f` (`]` or `ArrowRight`, steps `+1 / fps` sec), and toggle switch `Platform Chrome Overlay (ON/OFF)`.

### 3.5 Right Stage — Prioritized CapCut Fix Queue (`FixQueue.tsx`)
- Filter tabs with live counts: `All`, `Critical & High`, `Hygiene & UI`, `Pacing & Audio`, `Cognitive & Hook`, plus a collapsible `CapCut Export Preset` reference card at the bottom.
- Each `DiagnosticEvent` card displays:
  - Severity badge (`CRITICAL` `#B83A3A`, `HIGH` `#C46344`, `WARN` `#B8791F`, `MEDIUM` `#6B6860`, `INFO` `#3D7A5A`),
  - Clickable monospace timecode pill `MM:SS:FF -> MM:SS:FF`,
  - Editorial title + concise explanation,
  - Tactile `#EFECE4` inset block labeled **`CAPCUT FIX`** with a 1-click `Copy Recipe` icon button.
- **Click Interaction:** Clicking a card:
  1. Sets `selectedDiagnostic` highlight state,
  2. Seeks `videoRef.current.currentTime = ev.start_sec` (`<50ms`),
  3. Automatically enables `Show Platform Chrome` if `ev.code === "SAFEZONE_CAPTION_OCCLUSION"`,
  4. Highlights `[ev.start_sec, ev.end_sec]` as a soft Terracotta span on the bottom oscilloscope.

### 3.6 Bottom Dock — Synchronized 4-Track `<canvas>` Oscilloscope (`FlightOscilloscope.tsx`)
- **Strict Low-CPU Performance Architecture (Critical for 2-Core Celeron):**
  - Use **two stacked `<canvas>` layers**:
    1. `staticCanvasRef` (redrawn **only** on report load, window resize, or `selectedDiagnostic` change): renders the `#FAF9F5` parchment grid, `0–3s Hook Gate` vertical zone shading, all 4 data tracks, and selected diagnostic highlight band.
    2. `overlayCanvasRef` (transparent top layer redrawn inside `requestAnimationFrame` while playing or scrubbing): clears and draws **only** the `1.5px` Terracotta playhead needle (`#D97757`) and floating `MM:SS:FF` playhead tag!
  - **Zero React `setState` at 60fps!** Only update React timecode state when `MM:SS:FF` frame string changes or via direct ref DOM text update during playback, keeping CPU usage under `4%` on Celeron!
- **Four Synchronized Data Tracks:**
  1. **Track 1 — Retention Risk & Narrative Pivots (`44px`):** Smooth curve of `retention_risk_curve_1s[].risk_score` (`#D97757` `2px` stroke + `rgba(217,119,87,0.12)` fill), plus diamond markers at `narrative.pivot_timestamps` (`#3D7A5A`).
  2. **Track 2 — Cognitive Load $CLI_t$ (`36px`):** 1-second rounded bars of `cognitive_load.windows_1s[].cli_score` colored `#D5D1C6` (`OPTIMAL <=45`), `#C2852C` (`ELEVATED 45–70`), `#B83A3A` (`OVERLOAD >70`).
  3. **Track 3 — Motion, Shake & Shot Cuts (`36px`):** `timeseries_1s[].subject_motion` (`#3D7A5A` soft area) + `camera_shake` (`#B83A3A` warning spikes) + crisp vertical ticks at `shot_cuts[].time_sec` (topped with a small `#191918` dot when `audio_synced == true`).
  4. **Track 4 — Audio RMS & Dead-Air Spans (`36px`):** Normalized `rms_dbfs` (`-50..0 dBFS`) vertical waveform bars in `#8C887E`, overlaid with Muted Brick translucent blocks on `dead_air_spans` and Sage Olive blocks on `prosody.rhetorical_pauses`.
- **Pointer Scrubbing Physics:** `onPointerDown` + `setPointerCapture` + `onPointerMove` computes `t = clamp(0, duration, (x - trackLeft) / trackWidth * duration)` and sets `video.currentTime = t` immediately for buttery-smooth timeline scrubbing.
