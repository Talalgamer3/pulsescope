# PulseScope Pre-Publish Flight Sheet — `Car_ceiling_light_projection_b303c5f3_1080p.mp4`

## 1. Three Orthogonal Flight Clearances

| Flight Gate | Status | Score | Summary |
| :--- | :---: | :---: | :--- |
| **Ingest & CapCut Hygiene** | **[FAIL]** | `25/100` | 4 technical/UI hygiene issue(s) flagged. |
| **3s Seed Cohort Clarity** | **[PASS]** | `100/100` | 0–5s inferred seed cohort topics: plugged, tiny, christmas. |
| **Retention Architecture** | **[WARN]** | `66/100` | Archetype=FAST_EDUTAINMENT | Hook=48, Prosody=96, Narrative=72, MeanCLI=3.1. |

## 2. Profile & Audience Signals

- **Content Archetype:** `FAST_EDUTAINMENT`
- **Inferred 0–5s Seed Audience Tags:** `plugged`, `tiny`, `christmas`
- **Video Spec:** `1080x1920` · `24.0 fps` (CFR) · `h264` · `primaries=bt709` · `5.51 Mbps`
- **Audio Spec:** `LUFS=-23.6` · `TruePeak=-6.7 dBTP` · `VocalSNR=3.69 dB`
- **Speech & Prosody:** `WPM=172.9` · `PitchStd=6.346 st (EXPRESSIVE)` · `MeanCLI=3.1` (Peak `15.0`)
- **Offline Runtime:** `63.25s` · `Peak RSS 120.6 MB`

## 3. Ordered CapCut Timeline Fixes (`MM:SS:FF` Playhead)

| Priority | Playhead (`MM:SS:FF`) | Code & Issue | Exact CapCut Fix Recipe |
| :---: | :---: | :--- | :--- |
| **CRITICAL** | `00:01:12` -> `00:02:00` | **SAFEZONE_CAPTION_OCCLUSION**: Burned-In Caption Covered by Platform UI | In CapCut: Click Caption Track -> Text -> Basic -> check 'Apply to all' -> drag text UP above the bottom quarter (set Position Y between -350 and -550 on a 1080x1920 canvas, keeping left/right clear of icons). |
| **HIGH** | `00:00:00` -> `00:12:23` | **AUDIO_TOO_QUIET**: Audio Mix Too Quiet for Mobile Feed | In CapCut: Select Main Clip -> Audio -> Basic -> check 'Loudness normalization' (targets ~-14 LUFS) and raise Voice Volume if needed. |
| **HIGH** | `00:04:12` -> `00:06:00` | **SAFEZONE_CAPTION_OCCLUSION**: Burned-In Caption Covered by Platform UI | In CapCut: Click Caption Track -> Text -> Basic -> check 'Apply to all' -> drag text UP above the bottom quarter (set Position Y between -350 and -550 on a 1080x1920 canvas, keeping left/right clear of icons). |
| **HIGH** | `00:07:00` -> `00:12:12` | **SAFEZONE_CAPTION_OCCLUSION**: Burned-In Caption Covered by Platform UI | In CapCut: Click Caption Track -> Text -> Basic -> check 'Apply to all' -> drag text UP above the bottom quarter (set Position Y between -350 and -550 on a 1080x1920 canvas, keeping left/right clear of icons). |
| **WARN** | `00:00:00` -> `00:12:23` | **MISSING_SHARE_OR_SAVE_TRIGGER**: No Clear Save or Share Expansion Trigger Detected | In CapCut: Overlay a compact numbered checklist/spec card viewers want to Save, or sharpen your takeaway into a bold, DM-worthy stance. |

## 4. Recommended CapCut Export Settings

```text
Resolution:            1080p (1080 x 1920, 9:16)
Bitrate:               Recommended (or Custom 15,000 kbps CBR/VBR)
Codec:                 H.264
Format:                MP4
Frame rate:            30fps (Constant)
Smart HDR / Color:     OFF (SDR Rec.709)
Audio Normalization:   Enable 'Loudness normalization' (~-14 LUFS)
Default Ending Clip:   DELETE before export
```
