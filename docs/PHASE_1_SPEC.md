# Phase 1 Technical Specification: Headless Offline Engine — Layer 1 & Layer 2 (CapCut Edition)

- **Module Namespace:** `pulsescope.phase1`
- **Target Schedule:** Days 1–3
- **Runtime Mode:** 100% Offline, Sequential Low-RAM Streaming (`Peak RSS <= 350 MB` in Phase 1)
- **Primary User Persona:** CapCut Desktop & CapCut Mobile Editor

---

## 1. Repository Layout (Phase 1 Scope)

```text
pulsescope/
├── pyproject.toml
├── models/
│   └── face_detection_yunet_2023mar.onnx   # 230 KB OpenCV YuNet face model
├── scripts/
│   ├── bootstrap_offline.ps1               # Installs/verifies portable FFmpeg, Tesseract, YuNet, Whisper.cpp
│   ├── verify_offline_env.py               # Checks CPU ISA (SSE4.2 vs AVX2), RAM, binaries, zero-network guard
│   └── generate_phase1_fixtures.py         # Synthesizes the 6 sabotaged CapCut defect test videos via FFmpeg
├── src/pulsescope/
│   ├── __init__.py
│   ├── config.py                           # Thresholds, CapCut safe-zone polygons, hardware thread caps
│   ├── schemas/
│   │   ├── common.py                       # Timecode (MM:SS:FF), BoundingBoxNorm, DiagnosticEvent
│   │   └── phase1_models.py                # Layer1Report, Layer2Report, Phase1Bundle
│   ├── utils/
│   │   ├── timecode.py                     # Seconds <-> CapCut MM:SS:FF frame-accurate converter
│   │   └── ffmpeg_runner.py                # Safe subprocess wrappers & streaming frame generators
│   └── phase1/
│       ├── stream_inspector.py             # ffprobe + Smart HDR + VFR + CapCut fake-60fps & upscale checks
│       ├── audio_hygiene.py                # ebur128 LUFS/dBTP/LRA + Speech-band vs BGM SNR check
│       ├── safezone_capcut.py              # 2fps YuNet + CV2 text/WinOCR + CapCut watermark/end-slate gate
│       ├── sensory_oscilloscope.py         # 10fps 180x320 LK optical flow (shake vs motion), cuts, dead-air
│       └── pipeline.py                     # Sequential orchestrator + gc.collect() memory guard
└── tests/
    └── test_phase1_gate.py                 # Automated Day-3 Pass/Fail Validation Suite
```

---

## 2. CapCut Coordinate & Timecode Conventions

1. **CapCut Playhead Timecode (`MM:SS:FF`):**
   CapCut Desktop and Mobile display timeline positions in `Minutes:Seconds:Frames` (`00:00:00` to `MM:SS:(fps-1)`), NOT decimal milliseconds.
   $$\text{MM} = \lfloor t / 60 \rfloor, \quad \text{SS} = \lfloor t \bmod 60 \rfloor, \quad \text{FF} = \min\left(\text{round}(\text{fps}) - 1,\ \lfloor (t - \lfloor t \rfloor) \cdot \text{round}(\text{fps}) \rfloor\right)$$
   Every `DiagnosticEvent` MUST include `start_sec`, `end_sec`, `capcut_tc_in` (`MM:SS:FF`), `capcut_tc_out` (`MM:SS:FF`), and `capcut_action_recipe` (exact CapCut UI steps).

2. **Normalized Safe-Zone Polygons (`[0.0, 1.0]` Coordinate Space):**
   All bounding boxes normalize to `width = 1.0, height = 1.0` (`top-left = (0.0, 0.0)`), ensuring identical math across `720x1280`, `1080x1920`, and `2160x3840` exports:

   | Preset ID | Safe X Range `[x_min, x_max]` | Safe Y Range `[y_min, y_max]` | Occluded Danger Zones Modeled |
   | :--- | :--- | :--- | :--- |
   | `tiktok` | `[0.045, 0.865]` | `[0.095, 0.790]` | Top search/LIVE header (`9.5%`), right avatar/like/share stack (`13.5%`), bottom username + caption + Shop pill + sound ticker (`21.0%`). |
   | `reels` | `[0.045, 0.875]` | `[0.110, 0.780]` | Top Reels header (`11.0%`), right icon rail (`12.5%`), bottom handle + caption + audio pill (`22.0%`). |
   | `shorts` | `[0.045, 0.860]` | `[0.120, 0.765]` | Top subscriptions/search bar (`12.0%`), right rail (`14.0%`), bottom channel subscribe button + title + Remix bar (`23.5%`). |
   | `universal_capcut` *(Default)* | **`[0.045, 0.860]`** | **`[0.120, 0.765]`** | Strictest envelope guaranteed visible across TikTok, Reels, and Shorts simultaneously (`900x1238 px` equivalent on `1080x1920`). |

   **CapCut Canvas Position Translation:** CapCut Desktop's `Basic -> Position Y` places `(0, 0)` at frame center. Default CapCut *Auto Captions* spawn around `y_norm = 0.82–0.88` (directly occluded!). Whenever a caption violates `y_max > 0.765`, emit recipe:
   > *"In CapCut: Click Caption Track -> Text -> Basic -> Check 'Apply to all' -> Drag text box UP above the bottom quarter (set Position Y between `-350` and `-550` on a 1080x1920 canvas, or center-low)."*

---

## 3. Layer 1 Component Specifications (`pulsescope.phase1`)

### 3.1 `stream_inspector.py` — Container, Color Space & CapCut Export Traps
Invoke `ffprobe -v quiet -print_format json -show_format -show_streams <input>` and evaluate:

| Check ID | Condition Triggering Alert | Severity | CapCut-Specific Root Cause & Fix Recipe |
| :--- | :--- | :--- | :--- |
| `ASPECT_NOT_VERTICAL` | `abs((width / height) - (9 / 16)) > 0.02` | `CRITICAL` | Project left on `16:9` or `1:1` ratio. *Fix: CapCut -> Ratio button below player -> Select `9:16`.* |
| `CAPCUT_SMART_HDR_TRAP` | `color_primaries == "bt2020"` OR `color_transfer in ("arib-std-b67", "smpte2084")` | `CRITICAL` | User enabled CapCut **"Smart HDR"** or exported iPhone Dolby Vision raw without SDR conversion; causes washed-out gray/neon blowout on Instagram Reels. *Fix: CapCut -> Modify -> Color Space: `SDR (Rec.709)`, turn OFF 'Smart HDR' on export.* |
| `VARIABLE_FRAMERATE_DRIFT` | `abs(r_frame_rate - avg_frame_rate) > 0.5` | `CRITICAL` | Screen recording / raw phone VFR passed through; causes progressive lip-sync drift after TikTok/Reels transcode. *Fix: Re-export from CapCut at Constant `30fps` or `60fps`.* |
| `FAKE_60FPS_INTERPOLATION` | `fps >= 55` AND `>= 42%` of consecutive frame pairs in first `5s` have mean absolute luma diff `< 0.6` | `WARN` | `30fps` phone footage exported at `60fps` in CapCut, doubling bitrate strain per unique frame. *Fix: CapCut Export -> Frame rate: `30fps` to match source footage.* |
| `FAKE_4K_UPSCALE_BLOAT` | `height >= 3000` AND median `360p`-normalized vs native Laplacian sharpness ratio indicates `<1080p` optical detail, OR `bitrate > 32 Mbps` | `WARN` | Exporting `4K` / high-bitrate from `1080p` timeline triggers harsh platform cloud re-compression macroblocking. *Fix: CapCut Export -> Resolution: `1080p`, Bitrate: `Recommended` (or Custom `15 Mbps`), Codec: `H.264`.* |
| `LOW_RESOLUTION_SOFT` | `width < 1080` OR `height < 1920` | `WARN` | Exported at `720p` or `480p`. *Fix: CapCut Export -> Resolution: `1080p`.* |
| `DURATION_OUT_OF_BOUNDS` | `duration > 90.0` (hard reject `>180s`) | `WARN` | Prototype optimized for `<90s` short-form reels. |

### 3.2 `audio_hygiene.py` — Loudness, Clipping & Vocal Clarity Gate
1. Run `ffmpeg -nostats -i <input> -af ebur128=peak=true -f null -` (parse stderr summary for `I:` Integrated LUFS, `LRA:` Loudness Range, `Peak:` dBTP). Handle silent/no-audio streams cleanly (`has_audio = False` -> emit `NO_AUDIO_STREAM` `CRITICAL`).
2. Extract temporary mono `16,000 Hz` 16-bit PCM `.wav` (`~1.9 MB` on disk for a `60s` clip; reused by Layer 2 & Phase 2).
3. Compute **Vocal-Band Prominence Proxy**: Apply 4th-order Butterworth bandpass (`300 Hz – 3,400 Hz` speech presence band) vs. out-of-band (`60–250 Hz` bass + `4,000–8,000 Hz` highs) over active audio windows (`RMS > -42 dBFS`).
4. Thresholds & CapCut Recipes:
   - `AUDIO_TOO_QUIET` (`I < -17.5 LUFS` -> `HIGH`): *"CapCut -> Select Main Clip -> Audio -> Basic -> Check 'Loudness normalization' (targets ~-14 LUFS)."*
   - `AUDIO_OVER_COMPRESSED` (`I > -10.5 LUFS` -> `WARN`): *"Platform limiter will squash dynamics; lower master clips by 3–4 dB in CapCut."*
   - `TRUE_PEAK_CLIPPING` (`Peak > -0.8 dBTP` -> `HIGH`): *"Causes distortion after AAC/Opus mobile compression. Lower peak SFX/voice volume by 2 dB in CapCut."*
   - `VOCAL_DROWNED_BY_BGM` (Speech-to-Band energy ratio `< +3.5 dB` when speech is present -> `HIGH`): *"Background music is masking voice clarity. In CapCut -> Click Music Track -> Lower Volume to `-16 dB` to `-20 dB`, and enable 'Enhance voice' (30–40%) on main track."*

### 3.3 `safezone_capcut.py` — 2fps Safe-Zone, CapCut End-Slate & Loop Seam Gate
Stream `360x640` `rgb24` frames via FFmpeg pipe at `2.0 fps` (plus exact `first 5` and `last 15` frames at native `fps` for head/tail loop inspection) — **never hold more than 2 frames in RAM**:
1. **Primary Face Detection:** Run OpenCV `cv2.FaceDetectorYN` (`YuNet`, `score_threshold=0.65`) on `360x640` frame. Flag `FACE_SAFEZONE_CLIP` (`WARN`) if primary face box overlaps occluded UI zone by `> 20%` for `>= 1.5s`.
2. **Dual-Stage Visual Caption & OCR Extraction:**
   - Run OpenCV morphological black-hat/top-hat + high-contrast stroke grouping to locate burned-in text boxes (`<8ms`), then run `winocr` (or `pytesseract` fallback) on cropped candidate text bands + corner watermark zones (`top-left`, `top-right`, `bottom-left`, `bottom-right`).
   - Store timestamped `OCRFrameObservation(time_sec, text, bbox_norm, word_count)` into Phase 1 output bundle (reused directly by Phase 2 Cognitive Load Index — **zero duplicate OCR pass!**).
   - **Safe-Zone Rule (`SAFEZONE_CAPTION_OCCLUSION` — `CRITICAL` in `0–3s`, `HIGH` after `3s`):** Triggered if any caption box with `>= 2` characters has `occluded_area / box_area > 0.10` outside `safe_polygon`.
3. **CapCut End-Slate & Watermark Detector:**
   - `CAPCUT_END_SLATE_DETECTED` (`CRITICAL`): In final `3.0s`, OCR matches `"capcut"` (case-insensitive, fuzzy `>= 80`) OR (`mean_luma < 30` dark background + centered bright template logo burst after scene cut). *Fix: "Delete the trailing 'Ending' clip at the end of your CapCut timeline (or disable 'Add default ending' in CapCut Settings -> Edit)."*
   - `WATERMARK_DETECTED` (`CRITICAL`): Corner crops match `"tiktok"`, `"capcut"`, `"reels"`, `"veed"`, `"inshot"` across `>= 3` sampled frames.
4. **Loop Seam & Tail Defect Check:**
   - `TRAILING_BLACK_OR_FREEZE` (`HIGH`): Final `0.15s–2.0s` contains black frames (`mean_luma < 12`) or frozen frame (`frame_diff < 0.4` for `>0.6s` with silent audio). *Fix: "Zoom in on end of CapCut timeline, press `Ctrl+B` before the dead tail, and press `Delete` so the video loops cleanly."*
   - Compute `loop_visual_continuity_score` (`0–100`): HSV histogram similarity + audio RMS continuity between `last active frame` and `frame 0`.

---

## 4. Layer 2 Component Specifications (`sensory_oscilloscope.py`)

Stream `180x320` frames via FFmpeg pipe at **`10.0 fps`** (`600` tiny frames total for a `60s` clip; `< 25 MB` RAM):

1. **Camera-Shake vs. Productive Motion Separation (`100ms` steps, aggregated to `1.0s` bins):**
   - Track sparse Shi-Tomasi corners (`maxCorners=80`) via `cv2.calcOpticalFlowPyrLK`.
   - Fit global translation/scale affine transform (`cv2.estimateAffinePartial2D` with RANSAC):
     - **Global Camera Shake (`camera_shake_score`):** High-frequency sign-reversing frame-to-frame translation jitter (`zero-crossing rate >= 4 Hz` on `(dx, dy)` vectors). Penalized as chaotic handheld shake (`EXCESSIVE_CAMERA_SHAKE` -> *"Apply CapCut -> Video -> Basic -> Stabilize: 'Recommended'"*).
     - **Intentional Keyframe Zoom / Pan (`controlled_camera_motion`):** Smooth monotonic scale change (`|scale - 1.0|`) or smooth directional pan over `>= 0.5s`. Rewarded as purposeful motion.
     - **Foreground / B-Roll Activity (`subject_motion_score`):** Residual optical-flow magnitude of RANSAC outliers / foreground region after subtracting global camera motion.

2. **Shot Cut & Pattern-Interrupt Cadence:**
   - Compute `hsv_bhattacharyya_dist` (`H-S` 2D histogram) + `mean_abs_luma_diff` between consecutive `10 fps` frames.
   - Register `ShotCut(time_sec, capcut_tc, cut_strength)` when `hsv_dist > 0.38` OR (`hsv_dist > 0.24` AND `luma_diff > 24.0`), enforcing minimum refractory gap of `0.20s` (ignores 1-frame flash SFX).
   - Flag `STATIC_VISUAL_DEAD_ZONE` (`MEDIUM`, upgraded or suppressed by Phase 2 Archetype Router): `inter_cut_interval > 4.5s` with `subject_motion_score < P25` AND `controlled_camera_motion == 0` AND zero new OCR caption events.
   - Flag `OVER_EDIT_WHIPLASH` (`WARN`): `>= 5` hard cuts inside any rolling `3.5s` window (`inter_cut_interval < 0.7s` sustained).

3. **Vocal Dead-Air & Audio-Visual Beat Sync (`16kHz` PCM `.wav`):**
   - Compute `25ms` sliding RMS envelope (in `dBFS`) + `300–3400 Hz` speech-band energy + positive half-wave rectified **Spectral Flux** (`STFT n_fft=512, hop=400` -> `25ms` bins).
   - **Intro Hesitation (`INTRO_DEAD_AIR` — `CRITICAL`):** First audio/speech onset occurs at `t > 0.30s` (`>9` frames of dead breath/silence at start of video). *Fix: "In CapCut, zoom into `00:00:00`, place playhead right before your first word waveform spike, and press `Q` (Ripple Trim Left)."*
   - **Mid-Video Dead Air (`MID_CLIP_DEAD_AIR` — `HIGH`):** Any silence span (`RMS < max(-42 dBFS, median_speech_rms - 18 dB)`) lasting **`> 0.40s`** during spoken sections (Phase 2 refines whether a `0.40–0.65s` pause is a deliberate dramatic pause before a reveal vs. sloppy editing).
   - **Cut-to-Audio Sync Score (`0–100`):** Percentage of `ShotCut` timestamps landing within `±120ms` (`±1` `10fps` frame) of a Spectral Flux peak or speech onset (*CapCut Auto-Beat / SFX whoosh alignment metric*).

---

## 5. Phase 1 JSON Contract (`Phase1Bundle`)

```json
{
  "schema_version": "1.0.0-offline",
  "input_meta": {
    "filename": "draft_v1.mp4",
    "duration_sec": 34.5,
    "width": 1080,
    "height": 1920,
    "fps": 30.0,
    "is_vfr": false,
    "codec": "h264",
    "color_primaries": "bt709",
    "color_transfer": "bt709",
    "bitrate_mbps": 14.2,
    "platform_preset": "universal_capcut"
  },
  "layer1_hygiene": {
    "status": "PASS | WARN | FAIL",
    "score": 88,
    "audio_metrics": {
      "has_audio": true,
      "integrated_lufs": -14.3,
      "true_peak_dbtp": -1.2,
      "lra_lu": 5.8,
      "speech_to_bgm_snr_db": 8.4
    },
    "safezone_summary": {
      "preset": "universal_capcut",
      "caption_collision_count": 0,
      "face_collision_count": 0,
      "capcut_end_slate_detected": false,
      "watermark_detected": false,
      "trailing_defect_sec": 0.0,
      "loop_continuity_score": 76.5
    },
    "ocr_timeline": [
      {
        "time_sec": 0.5,
        "text": "STOP USING SMART HDR",
        "word_count": 4,
        "bbox_norm": [0.12, 0.42, 0.88, 0.54],
        "in_safe_zone": true
      }
    ]
  },
  "layer2_sensory": {
    "cuts_per_minute": 24.3,
    "shot_cuts": [
      { "time_sec": 1.8, "capcut_tc": "00:01:24", "strength": 0.62, "audio_synced": true }
    ],
    "dead_air_spans": [
      { "start_sec": 0.0, "end_sec": 0.45, "duration_sec": 0.45, "capcut_tc_in": "00:00:00", "capcut_tc_out": "00:00:13", "is_intro": true }
    ],
    "cut_audio_sync_score": 82.0,
    "mean_subject_motion": 3.4,
    "mean_camera_shake": 0.6,
    "timeseries_1s": [
      {
        "sec": 0,
        "subject_motion": 4.1,
        "camera_shake": 0.4,
        "controlled_zoom": 0.15,
        "cut_count": 1,
        "rms_dbfs": -13.8,
        "spectral_flux": 0.74
      }
    ]
  },
  "phase1_diagnostics": [],
  "runtime_telemetry": {
    "wall_time_sec": 4.12,
    "peak_rss_mb": 268.4
  }
}
```

---

## 6. Day-3 Pass/Fail Validation Gate (`tests/test_phase1_gate.py`)

Phase 1 is **BLOCKED from advancing to Phase 2** until `pytest tests/test_phase1_gate.py` passes **100% of these deterministic checks** using auto-generated FFmpeg synthetic fixtures (`scripts/generate_phase1_fixtures.py`):

1. **Fixture 1 (`fixture_clean_capcut.mp4`):** `15s`, `1080x1920`, `30fps CFR`, `bt709`, `-14.0 LUFS`, centered safe text at `y_norm=0.55`, tight intro -> **Must return `layer1_hygiene.status == "PASS"` with `0` false-positive `CRITICAL`/`HIGH` alerts.**
2. **Fixture 2 (`fixture_smart_hdr_vfr.mp4`):** Tagged `bt2020` / `arib-std-b67` + VFR timestamps -> **Must emit both `CAPCUT_SMART_HDR_TRAP` (`CRITICAL`) and `VARIABLE_FRAMERATE_DRIFT` (`CRITICAL`).**
3. **Fixture 3 (`fixture_quiet_clipped_audio.mp4`):** `-23 LUFS` body with a `0.0 dBFS` transient spike -> **Must emit `AUDIO_TOO_QUIET` and `TRUE_PEAK_CLIPPING`.**
4. **Fixture 4 (`fixture_occluded_caption_and_endslate.mp4`):** Burned-in text `"3 SECRETS"` at `Y=1740 px` (`y_norm=0.906`) + `2.0s` dark `"CapCut"` outro -> **Must emit `SAFEZONE_CAPTION_OCCLUSION` and `CAPCUT_END_SLATE_DETECTED` (`CRITICAL`).**
5. **Fixture 5 (`fixture_intro_dead_air_and_shake.mp4`):** `0.55s` leading silence + synthetic `8 Hz` high-frequency frame jitter -> **Must emit `INTRO_DEAD_AIR` (`00:00:00` to `00:00:16`) and `EXCESSIVE_CAMERA_SHAKE`, WITHOUT crediting the shake as high `subject_motion`.**
6. **Hardware Budget Gate:** On a `30s 1080p30` fixture, `peak_rss_mb <= 400 MB` and `wall_time_sec <= 12.0s` on a 2-core Celeron (`<= 4.0s` on 8-core CPU).
