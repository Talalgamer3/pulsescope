# Phase 2 Technical Specification: 100% Offline Cognitive & Narrative Engine + Day-6 Benchmark Gate

- **Module Namespace:** `pulsescope.phase2`
- **Target Schedule:** Days 4–6
- **Runtime Mode:** 100% Offline, Zero Cloud APIs, Subprocess-Isolated Memory (`Peak RSS <= 550 MB`)
- **Hard Milestone:** Must pass the **30-Video Adversarial Separation Benchmark** before any Frontend UI code is written.

---

## 1. Architectural Strategy: How Layer 3 Works 100% Offline on `< 4 GB` RAM

Cloud wrappers dump keyframes into a 100B+ cloud VLM. On an offline `2-core / 3.77 GB RAM` host, loading a 7B Vision-Language Model causes immediate OS swap lockup. PulseScope solves Layer 3 offline with **deterministic psychophysics + psycholinguistics + acoustic prosody**:

1. **Subprocess-Isolated Word-Level ASR (`whisper.cpp`):** Runs `whisper-cli.exe` (`ggml-tiny.en-q5_1.bin`, `31 MB`) in a standalone child process on the `16kHz` `.wav` generated in Phase 1, writes word-timestamped JSON, and **terminates immediately**—returning 100% of its `~180 MB` RAM to the OS before Python runs cognitive analysis.
2. **Acoustic Prosody Extraction (`prosody_analyzer.py`):** Distinguishes **engaging human storytelling** (expressive F0 pitch variance `>= 2.2 semitones`, crisp syllable cadence, deliberate rhetorical pauses) from **monotone boredom or chaotic noise**—giving calm talking-head videos the exact mathematical signal they deserve without requiring camera movement.
3. **Deterministic Cognitive Load Index ($CLI_t$):** Models **Mayer's Dual-Channel Multimedia Overload** every second using exact WPM velocity, CapCut caption block length, ASR-vs-OCR Levenshtein desynchronization (`rapidfuzz`), and cut density.
4. **Finite-State Hook, Open-Loop & Cohort Engine (`narrative_heuristics.py`):** Evaluates `0–3.5s` hook grammar, `0–5s` domain noun/entity specificity (detecting **Cohort Semantic Vacuum**), middle contrastive re-hooks (`every 6–10s`), premature payoff closure markers, and Share/Save utility triggers—with `0.0` run-to-run variance!
5. **Optional Pluggable Micro-SLM Adapter (`slm_optional.py`):** Clean interface (`OfflineHookRewriterProtocol`) defaulted to `DeterministicTemplateRewriter` (`0 MB` RAM) on `< 6 GB` RAM hosts, with an opt-in `--enable-local-slm` flag (`llama-cli.exe` + `Qwen2.5-0.5B-Instruct-Q4_K_M.gguf`, `350 MB`) for higher-RAM machines.

---

## 2. Repository Additions (Phase 2 Scope)

```text
pulsescope/
├── models/
│   └── ggml-tiny.en-q5_1.bin               # 31 MB quantized Whisper model (100% offline)
├── src/pulsescope/
│   ├── schemas/
│   │   └── phase2_models.py                # WordToken, CognitiveWindow, OpenLoopSpan, FlightReportJSON
│   ├── phase2/
│   │   ├── asr_offline.py                  # Subprocess wrapper for whisper.cpp (-ojf -ml 1 -t 2)
│   │   ├── prosody_analyzer.py             # F0 pitch variance (semitones), vocal cadence, rhetorical pauses
│   │   ├── cognitive_load.py               # Per-second CLI_t + CapCut caption words-per-block audit
│   │   ├── narrative_heuristics.py         # 0-3s Hook Grammar, Cohort Specificity, Open-Loop & Payoff FSM
│   │   ├── archetype_fusion.py             # 4-Archetype classifier + weight routing + 3 Clearances
│   │   └── capcut_exporter.py              # Generates CapCut_Flight_Sheet.md + CapCut_Markers.csv (MM:SS:FF)
│   └── cli.py                              # Unified CLI: `pulsescope analyze` & `pulsescope benchmark`
└── tests/
    ├── test_phase2_unit.py                 # Unit tests for CLI_t, Hook FSM, Archetype Router, Repeatability
    └── benchmark_30_corpus.py              # Day-6 30-Video Adversarial Benchmark Harness (Spearman + Gates)
```

---

## 3. Mathematical & Algorithmic Specifications (`pulsescope.phase2`)

### 3.1 `asr_offline.py` — Subprocess Word-Timestamped ASR
- Execute:
  `whisper-cli -m models/ggml-tiny.en-q5_1.bin -f <temp_16k.wav> -ojf -ml 1 -sow -t 2 -np`
  *(Note: `-ojf` emits full JSON with token/word timestamps; `-ml 1 -sow` splits on word boundaries so every word gets exact `[t_start_sec, t_end_sec]` bounds and confidence `p`.)*
- Compute `speech_coverage_ratio = total_voiced_word_span_sec / duration_sec`.
- **Graceful Non-Speech Fallback:** If `word_count < 5` OR `speech_coverage_ratio < 0.12`, set `is_speech_driven = False` and route directly to `VISUAL_MONTAGE_DEMO` or `CAPCUT_TEXT_SLIDESHOW` without penalizing missing WPM.

### 3.2 `prosody_analyzer.py` — Expressive Vocal Engagement (Solving the Talking-Head Problem)
Over voiced speech intervals from `16kHz` PCM:
1. Downsample voiced segments to `8,000 Hz`, apply `75–400 Hz` bandpass, and compute normalized autocorrelation F0 (`40ms` window, `20ms` hop) on voiced frames (`autocorr_peak >= 0.35`).
2. Convert valid F0 Hz values to semitones relative to speaker's median F0:
   $$s_i = 12 \cdot \log_2\left(\frac{F_{0,i}}{\text{median}(F_0)}\right)$$
3. Compute `pitch_std_semitones = std(s_i)` (robust IQR-clipped):
   - `< 1.35 semitones`: **Monotone / Flat Delivery** (`MONOTONE_VOCAL_DELIVERY` -> *"Voice sounds flat/robotic; re-record hook with stronger inflection or tighten pauses"*).
   - `1.35 – 2.20 semitones`: Neutral conversational delivery.
   - `> 2.20 semitones`: **High-Engagement Expressive Prosody** (grants up to `+22` bonus points to Retention Clearance in `TALKING_HEAD_STORY` mode!).
4. **Rhetorical Pause Classifier:** Re-evaluates Phase 1 `MID_CLIP_DEAD_AIR` spans (`0.38s – 0.70s`): if immediately preceded by an interrogative (`?`), contrastive token (`"but"`, `"until"`, `"except"`, `"truth"`), or pitch rise (`> +2.5 semitones`) AND followed by a key claim, reclassify from `DEAD_AIR` defect -> **`DRAMATIC_MICRO_PAUSE` (Positive Narrative Signal)**! Any pause `> 0.75s` without a visual/SFX event remains `MID_CLIP_DEAD_AIR`.

### 3.3 `cognitive_load.py` — Per-Second Cognitive Load Index ($CLI_t$)
For each integer second $t \in [0, \lfloor D \rfloor)$:
1. **Auditory Speech Load ($L_{\text{speech}, t}$):** Rolling `3.0s` `WPM_t`. Optimal zone is `140–190 WPM` ($L_{\text{speech}} = 0$). Above `190 WPM`:
   $$L_{\text{speech}, t} = \min\left(35.0,\ 35.0 \cdot \frac{\max(0, \text{WPM}_t - 190)}{70.0}\right)$$
   *(Separately flag `SLUGGISH_SPEECH_PACING` if sustained `WPM_t < 105` during spoken exposition.)*
2. **CapCut Caption Block Overload ($L_{\text{ocr}, t}$):** Count words visible in simultaneous OCR boxes (`words_on_screen_t`) and newly appearing OCR words/sec (`new_ocr_wps_t`):
   $$L_{\text{ocr}, t} = \min\left(30.0,\ 6.0 \cdot \max(0, \text{words\_on\_screen}_t - 5) + 5.0 \cdot \max(0, \text{new\_ocr\_wps}_t - 4.0)\right)$$
   *(Emits `CAPCUT_CAPTION_WALL_OF_TEXT` whenever `words_on_screen_t >= 9`: "In CapCut -> Auto Captions -> Animation/Style -> Split captions to 2–4 words per line.")*
3. **Dual-Channel Split-Attention Penalty ($L_{\text{desync}, t}$):** When BOTH speech (`>= 2 words` in `[t-0.5, t+1.5]`) AND burned-in text (`>= 3 words`) are active simultaneously, compute `sync_sim = rapidfuzz.fuzz.token_set_ratio(spoken_norm, ocr_norm) / 100.0`:
   $$L_{\text{desync}, t} = 25.0 \cdot \max(0.0,\ 0.75 - \text{sync\_sim}) / 0.75$$
   *(Synced CapCut Auto-Captions have `sync_sim >= 0.80` -> `0` penalty! Showing an unrelated paragraph meme while speaking fast yields `sync_sim < 0.25` -> `+25` cognitive overload spike!)*
4. **Visual Cut Density Load ($L_{\text{cut}, t}$):** `10.0 * max(0, cuts_in_rolling_2s - 2)`.
5. **Composite $CLI_t$:**
   $$CLI_t = \min\left(100.0,\ L_{\text{speech}, t} + L_{\text{ocr}, t} + L_{\text{desync}, t} + L_{\text{cut}, t}\right)$$
   - `CLI_t <= 45`: Optimal Flow
   - `45 < CLI_t <= 70`: Elevated Load (`WARN` if sustained `>= 3s`)
   - `CLI_t > 70`: **`COGNITIVE_OVERLOAD_SPIKE` (`HIGH`)** — viewer working memory saturated; high swipe-away risk.

### 3.4 `narrative_heuristics.py` — Deterministic Cohort, Hook & Open-Loop Engine
1. **0–5s Seed Cohort Clarity Audit (`cohort_clearance`):**
   - Merge normalized tokens from `ASR[0.0s..5.0s]` + `OCR[0.0s..5.0s]`.
   - Strip standard English stopwords PLUS a curated **150-word Clickbait/Vague Stoplist** (`"wait"`, `"watch"`, `"end"`, `"crazy"`, `"insane"`, `"guys"`, `"bro"`, `"literally"`, `"nobody"`, `"ready"`, `"part"`, `"pov"`, `"things"`).
   - Score remaining **Domain-Specific Content Tokens** (concrete nouns, technical/niche terms, action verbs, domain entities, specific quantities):
     - `>= 3` distinct domain tokens in `[0–5s]` (with `>= 1` in `[0–3s]`): **`PASS` (`Cohort Clarity >= 75`)** — outputs top-3 inferred seed-cohort keywords.
     - `1–2` domain tokens only appearing in `[3–5s]`: **`WARN` (`Delayed Topic Signal`)** — *"Move your core topic keyword into the first 2.5s spoken line or on-screen headline."*
     - `0` domain tokens in `[0–5s]`: **`FAIL` (`COHORT_SEMANTIC_VACUUM`)** — *"200-View Jail Trigger: Platform AI cannot tell who your target audience is in the first 5 seconds. Add a clear 3–5 word topic headline on screen at `00:00:00`."*

2. **0–3.5s Hook & Open-Loop Finite-State Scorer (`hook_score: 0–100`):**
   Evaluates `[0.0s–3.5s]` across 5 weighted dimensions:
   - *Cataphoric / Curiosity Gap Pattern (`0–35 pts`):* Matches curated regex/token constructions (`"why [X]..."`, `"how [X]..."`, `"this [one/single]..."`, `"[N] [mistakes/secrets/steps/ways/settings]..."`, `"stop [verb]-ing..."`, `"never [verb]..."`, `"what happens when..."`, `"the truth about..."`, `"i tried / tested [X]..."`).
   - *Immediate Visual + Text Anchor (`0–20 pts`):* Safe-zone headline or primary face + motion/cut present within `0.0s–0.6s`.
   - *Zero Throat-Clearing Penalty (`-30 pts`):* Penalizes greeting/filler openers (`"hey guys welcome back"`, `"so today i wanted to talk about"`, `"happy monday"`, `"um / uh"` in first `2.0s` -> emits `WEAK_THROAT_CLEARING_HOOK`).
   - *Stakes / Specificity (`0–25 pts`):* Concrete numbers, contrast pairs (`before/after`, `wrong/right`, `\$`, `%`, `seconds`), or high-arousal verbs.
   - *Vocal / Acoustic Punch (`0–20 pts`):* Speech onset `< 0.25s` + strong prosodic variance or transient hit in `0–1.5s`.

3. **Middle Re-Hook & Payoff Timing Audit:**
   - **Middle Sag Check (`MIDDLE_TENSION_SAG` — `HIGH`):** On videos `>= 20s`, scans `[3.5s .. 0.80*D]` in `8.0s` windows for **Escalation / Pivot Markers** (`"but"`, `"however"`, `"here's the catch"`, `"mistake number"`, `"step 2"`, `"even worse"`, `"instead"`, `"watch what happens"`) OR visual pattern interrupts. Any `> 9.0s` desert with zero pivot marker AND flat sensory curve triggers `MIDDLE_TENSION_SAG`.
   - **Premature Payoff / Outro Bleed (`PREMATURE_PAYOFF_OR_OUTRO_BLEED` — `HIGH`):** Scans for closure/CTA phrases (`"follow for more"`, `"like and subscribe"`, `"thanks for watching"`, `"comment below"`, `"link in bio"`, `"hope this helped"`, `"and that's it"`). If triggered before `max(D - 2.5s, 0.82 * D)`, flags exact `MM:SS:FF` cut point: *"Cut outro fluff! End the video within 0.5s of the final payoff word to protect completion & loop rate."*
   - **Tier-2 Expansion Trigger (`MISSING_SHARE_OR_SAVE_TRIGGER` — `WARN`):** Checks whether transcript/OCR contains either **Saveable Reference Density** (numbered steps, named settings/tools/measurements) or **Shareable Stance/Identity** (direct `"you / your friend"` framing, strong contrarian claim, dramatic reveal).

---

## 4. The 4-Archetype Router & Weight Matrix (`archetype_fusion.py`)

Before computing final `Retention Clearance`, classify the video deterministically:

1. **`TALKING_HEAD_STORY`:** `speech_coverage_ratio >= 0.60` AND `face_presence_ratio >= 0.45` AND `cuts_per_minute < 22`.
2. **`FAST_EDUTAINMENT`:** `speech_coverage_ratio >= 0.55` AND (`cuts_per_minute >= 22` OR `ocr_coverage_ratio >= 0.50`).
3. **`VISUAL_MONTAGE_DEMO`:** `speech_coverage_ratio < 0.35` AND (`cuts_per_minute >= 20` OR `mean_subject_motion >= P60`).
4. **`CAPCUT_TEXT_SLIDESHOW`:** `speech_coverage_ratio < 0.35` AND `ocr_coverage_ratio >= 0.45` AND `cuts_per_minute < 20`.
*(Fallback default if mixed: `FAST_EDUTAINMENT`.)*

### Archetype Retention Scoring Weights (Sums to `1.00` before Defect Penalties)
| Subscore Component (`0–100`) | `TALKING_HEAD_STORY` | `FAST_EDUTAINMENT` | `VISUAL_MONTAGE_DEMO` | `CAPCUT_TEXT_SLIDESHOW` |
| :--- | :---: | :---: | :---: | :---: |
| **Hook & Open-Loop Strength** | **0.35** | **0.30** | **0.20** | **0.30** |
| **Vocal Prosody & Pause Cadence** | **0.25** | **0.15** | **0.00** | **0.00** |
| **Narrative Escalation & Payoff Timing** | **0.25** | **0.20** | **0.10** | **0.25** |
| **Cognitive Load Flow ($100 - \overline{CLI}$)** | **0.10** | **0.15** | **0.10** | **0.25** |
| **Visual Motion & Cut Rhythm** | **0.05** *(No low-motion penalty!)* | **0.12** | **0.35** | **0.10** |
| **Audio-Visual Beat / Loop Continuity** | **0.00** | **0.08** | **0.25** | **0.10** |

> **Why This Wins the Day-6 Gate:** A deadpan, static-tripod talking-head storyteller with a killer curiosity gap (`90`), expressive voice (`85`), tight payoff (`88`), and clean cognitive load (`92`) scores **`87.7 / 100 (PASS)`** despite `0` cuts and near-zero optical flow! Meanwhile, a shaky, hyper-cut montage with throat-clearing or semantic vacuum fails Cohort Clearance and loses camera-shake/overload penalties.

---

## 5. CapCut Action Sheet & Marker Exporter (`capcut_exporter.py`)

For every analyzed video, output three files into `./reports/<video_stem>/`:
1. `flight_report.json` — Complete typed `FlightReportJSON` (Layer 1 + Layer 2 + Layer 3 + `retention_risk_curve_1s[]`).
2. `CapCut_Flight_Sheet.md` — Scannable editor checklist displaying:
   - **3 Orthogonal Clearances:** `[PASS/WARN/FAIL] Ingest Hygiene` | `[PASS/WARN/FAIL] 3s Cohort Clarity` | `[PASS/WARN/FAIL] Retention Architecture`
   - **Detected Archetype & Inferred 3s Seed Audience Tags**
   - **Ordered CapCut Timeline Fixes Table:** `Priority` | `Playhead In -> Out (MM:SS:FF)` | `Issue` | `Exact CapCut Desktop/Mobile Fix Recipe`
   - **Recommended CapCut Export Preset Box** tailored to any Layer 1 violations found.
3. `CapCut_Timeline_Markers.csv` — Columns: `marker_index,capcut_tc_in,capcut_tc_out,severity,layer,code,short_instruction`.

---

## 6. Day-6 Hard Stop Gate: 30-Video Adversarial Benchmark (`tests/benchmark_30_corpus.py`)

Build `pulsescope benchmark --manifest ./corpus/manifest.json` supporting both **real local creator `.mp4` corpora** AND an included **deterministic synthetic adversarial generator** (`scripts/generate_adversarial_mini_corpus.py` for CI smoke testing before dropping in the 30 real videos):

### `manifest.json` Schema
Each entry specifies `{ "file": "path.mp4", "bucket": "A_WINNER" | "B_FLOP" | "C_SABOTAGED", "is_calm_talking_head": bool, "actual_apv_pct": float | null, "injected_defects": ["CAPCUT_SMART_HDR_TRAP", ...] }`.

### Mandatory Pass Criteria (Must ALL Be Green Before Phase 3/4 Starts)
1. **Bucket C Technical & CapCut Defect Recall:** **`100%` (`10/10`)** exact recall on injected defects (`CAPCUT_SMART_HDR_TRAP`, `VARIABLE_FRAMERATE_DRIFT`, `SAFEZONE_CAPTION_OCCLUSION`, `CAPCUT_END_SLATE_DETECTED`, `AUDIO_TOO_QUIET`, `INTRO_DEAD_AIR`) with `0` crashes.
2. **Adversarial Talking-Head Separation:** At least **`80%` (`>= 4/5`)** of `Bucket A` `is_calm_talking_head=true` winners achieve `retention_clearance != "FAIL"` (`score >= 70`), AND mean `Bucket A` composite retention score exceeds mean `Bucket B` high-pacing flop score by **`>= 18.0 points`**.
3. **Rank-Order Correlation:** Spearman rank correlation across `Bucket A + Bucket B` (`N=20`) against ground-truth tier / `actual_apv_pct` achieves **$\rho \ge 0.60$** (`scipy.stats.spearmanr`).
4. **100% Offline Determinism:** Running the same video twice back-to-back with network interfaces disabled yields **`0.00` score delta** (`exact bit-identical DiagnosticEvents`) and **`Peak RSS <= 550 MB`**.
