# PulseScope Pre-Publish Flight Sheet — `Hand_plugging_device_in_car_f3410f08.mp4`

## 1. Three Orthogonal Flight Clearances

| Flight Gate | Status | Score | Summary |
| :--- | :---: | :---: | :--- |
| **Ingest & CapCut Hygiene** | **[FAIL]** | `0/100` | 7 technical/UI hygiene issue(s) flagged. |
| **3s Seed Cohort Clarity** | **[WARN]** | `57/100` | 0–5s inferred seed cohort topics: ten. |
| **Retention Architecture** | **[WARN]** | `54/100` | Archetype=CAPCUT_TEXT_SLIDESHOW | Hook=26, Prosody=50, Narrative=54, MeanCLI=0.0. |

## 2. Profile & Audience Signals

- **Content Archetype:** `CAPCUT_TEXT_SLIDESHOW`
- **Inferred 0–5s Seed Audience Tags:** `ten`
- **Video Spec:** `720x1280` · `24.0 fps` (CFR) · `h264` · `primaries=bt709` · `2.52 Mbps`
- **Audio Spec:** `LUFS=-25.3` · `TruePeak=0.1 dBTP` · `VocalSNR=-2.34 dB`
- **Speech & Prosody:** `WPM=0.0` · `PitchStd=0.0 st (NON_SPEECH)` · `MeanCLI=0.0` (Peak `0.0`)
- **Offline Runtime:** `12.21s` · `Peak RSS 118.2 MB`

## 3. Ordered CapCut Timeline Fixes (`MM:SS:FF` Playhead)

| Priority | Playhead (`MM:SS:FF`) | Code & Issue | Exact CapCut Fix Recipe |
| :---: | :---: | :--- | :--- |
| **CRITICAL** | `00:00:00` -> `00:05:00` | **SAFEZONE_CAPTION_OCCLUSION**: Burned-In Caption Covered by Platform UI | In CapCut: Click Caption Track -> Text -> Basic -> check 'Apply to all' -> drag text UP above the bottom quarter (set Position Y between -350 and -550 on a 1080x1920 canvas, keeping left/right clear of icons). |
| **HIGH** | `00:00:00` -> `00:12:00` | **AUDIO_TOO_QUIET**: Audio Mix Too Quiet for Mobile Feed | In CapCut: Select Main Clip -> Audio -> Basic -> check 'Loudness normalization' (targets ~-14 LUFS) and raise Voice Volume if needed. |
| **HIGH** | `00:00:00` -> `00:12:00` | **TRUE_PEAK_CLIPPING**: Audio True-Peak Clipping Risk | In CapCut: Lower peak SFX and voice clips by 2 dB (Audio -> Basic -> Volume) or turn ON 'Loudness normalization'. |
| **HIGH** | `00:00:00` -> `00:12:00` | **VOCAL_DROWNED_BY_BGM**: Background Music Masking Vocal Presence | In CapCut: Click Music Track -> lower Volume to -16 dB to -20 dB; on Main Voice Track -> enable 'Enhance voice' (30–40%). |
| **HIGH** | `00:00:00` -> `00:03:12` | **WEAK_CURIOSITY_HOOK**: Low Curiosity-Gap Tension in 0–3.5s Hook | In CapCut: Open with a specific curiosity gap or contrarian claim (e.g., 'Stop doing [X] — this 1 setting fixes [Y]') paired with bold safe-zone text. |
| **HIGH** | `00:07:00` -> `00:08:12` | **SAFEZONE_CAPTION_OCCLUSION**: Burned-In Caption Covered by Platform UI | In CapCut: Click Caption Track -> Text -> Basic -> check 'Apply to all' -> drag text UP above the bottom quarter (set Position Y between -350 and -550 on a 1080x1920 canvas, keeping left/right clear of icons). |
| **HIGH** | `00:09:12` -> `00:12:00` | **SAFEZONE_CAPTION_OCCLUSION**: Burned-In Caption Covered by Platform UI | In CapCut: Click Caption Track -> Text -> Basic -> check 'Apply to all' -> drag text UP above the bottom quarter (set Position Y between -350 and -550 on a 1080x1920 canvas, keeping left/right clear of icons). |
| **WARN** | `00:00:00` -> `00:05:00` | **COHORT_DELAYED_TOPIC_SIGNAL**: Delayed or Weak 0–3s Topic Indexing Signal | In CapCut at 00:00:00: Add a clear 3–5 word topic headline inside the safe zone naming your exact subject (e.g., 'CapCut Reels Export Fix'). |
| **WARN** | `00:00:00` -> `00:12:00` | **LOW_RESOLUTION_SOFT**: Below 1080p Export Resolution | In CapCut Export dialog: Change Resolution from 720p/480p to '1080p'. |
| **WARN** | `00:00:00` -> `00:12:00` | **MISSING_SHARE_OR_SAVE_TRIGGER**: No Clear Save or Share Expansion Trigger Detected | In CapCut: Overlay a compact numbered checklist/spec card viewers want to Save, or sharpen your takeaway into a bold, DM-worthy stance. |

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
