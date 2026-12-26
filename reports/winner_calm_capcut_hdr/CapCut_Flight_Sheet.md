# PulseScope Pre-Publish Flight Sheet — `winner_calm_capcut_hdr.mp4`

## 1. Three Orthogonal Flight Clearances

| Flight Gate | Status | Score | Summary |
| :--- | :---: | :---: | :--- |
| **Ingest & CapCut Hygiene** | **[WARN]** | `70/100` | 2 technical/UI hygiene issue(s) flagged. |
| **3s Seed Cohort Clarity** | **[PASS]** | `100/100` | 0–5s inferred seed cohort topics: cap, cut, smart. |
| **Retention Architecture** | **[PASS]** | `80/100` | Archetype=TALKING_HEAD_STORY | Hook=62, Prosody=89, Narrative=60, MeanCLI=10.5. |

## 2. Profile & Audience Signals

- **Content Archetype:** `TALKING_HEAD_STORY`
- **Inferred 0–5s Seed Audience Tags:** `cap`, `cut`, `smart`
- **Video Spec:** `1080x1920` · `30.0 fps` (CFR) · `h264` · `primaries=unknown` · `0.03 Mbps`
- **Audio Spec:** `LUFS=-18.2` · `TruePeak=-2.1 dBTP` · `VocalSNR=-0.75 dB`
- **Speech & Prosody:** `WPM=190.0` · `PitchStd=2.735 st (EXPRESSIVE)` · `MeanCLI=10.5` (Peak `35.0`)
- **Offline Runtime:** `9.25s` · `Peak RSS 118.7 MB`

## 3. Ordered CapCut Timeline Fixes (`MM:SS:FF` Playhead)

| Priority | Playhead (`MM:SS:FF`) | Code & Issue | Exact CapCut Fix Recipe |
| :---: | :---: | :--- | :--- |
| **HIGH** | `00:00:00` -> `00:20:21` | **AUDIO_TOO_QUIET**: Audio Mix Too Quiet for Mobile Feed | In CapCut: Select Main Clip -> Audio -> Basic -> check 'Loudness normalization' (targets ~-14 LUFS) and raise Voice Volume if needed. |
| **HIGH** | `00:00:00` -> `00:20:21` | **VOCAL_DROWNED_BY_BGM**: Background Music Masking Vocal Presence | In CapCut: Click Music Track -> lower Volume to -16 dB to -20 dB; on Main Voice Track -> enable 'Enhance voice' (30–40%). |
| **HIGH** | `00:03:15` -> `00:16:16` | **MIDDLE_TENSION_SAG**: Middle Retention Sag (>9s Without Re-Hook) | In CapCut: Add a pattern-interrupt B-roll overlay, punch-in zoom, or tighten exposition to hit your next tension pivot within 6–8 seconds. |
| **HIGH** | `00:03:16` -> `00:04:12` | **MID_CLIP_DEAD_AIR**: Mid-Clip Audio Dead-Air Gap | In CapCut: Split at 00:03:16 (Ctrl+B) and 00:04:12 (Ctrl+B), delete the silent breath/gap (or run CapCut -> Audio -> Auto Cut / Remove Filler Words). |
| **HIGH** | `00:08:08` -> `00:09:06` | **MID_CLIP_DEAD_AIR**: Mid-Clip Audio Dead-Air Gap | In CapCut: Split at 00:08:08 (Ctrl+B) and 00:09:06 (Ctrl+B), delete the silent breath/gap (or run CapCut -> Audio -> Auto Cut / Remove Filler Words). |
| **HIGH** | `00:12:10` -> `00:13:04` | **MID_CLIP_DEAD_AIR**: Mid-Clip Audio Dead-Air Gap | In CapCut: Split at 00:12:10 (Ctrl+B) and 00:13:04 (Ctrl+B), delete the silent breath/gap (or run CapCut -> Audio -> Auto Cut / Remove Filler Words). |
| **HIGH** | `00:14:15` -> `00:14:27` | **MID_CLIP_DEAD_AIR**: Mid-Clip Audio Dead-Air Gap | In CapCut: Split at 00:14:15 (Ctrl+B) and 00:14:27 (Ctrl+B), delete the silent breath/gap (or run CapCut -> Audio -> Auto Cut / Remove Filler Words). |
| **HIGH** | `00:17:22` -> `00:18:15` | **MID_CLIP_DEAD_AIR**: Mid-Clip Audio Dead-Air Gap | In CapCut: Split at 00:17:22 (Ctrl+B) and 00:18:15 (Ctrl+B), delete the silent breath/gap (or run CapCut -> Audio -> Auto Cut / Remove Filler Words). |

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
