export type Severity = "CRITICAL" | "HIGH" | "WARN" | "MEDIUM" | "INFO";
export type ClearanceStatus = "PASS" | "WARN" | "FAIL";
export type PlatformPreset = "universal_capcut" | "tiktok" | "reels" | "shorts";
export type LayerName =
  | "layer1_hygiene"
  | "layer2_sensory"
  | "layer3_cognitive"
  | "layer4_psychophysics";
export type ContentArchetype =
  | "TALKING_HEAD_STORY"
  | "FAST_EDUTAINMENT"
  | "VISUAL_MONTAGE_DEMO"
  | "CAPCUT_TEXT_SLIDESHOW";
export type AlgorithmicVerdict =
  | "CLEARED_FOR_EXPANSION"
  | "BORDERLINE_SEED_TEST"
  | "HIGH_200_VIEW_STALL_RISK";

export type BoundingBoxNorm = [number, number, number, number];

export interface DiagnosticEvent {
  code: string;
  layer: LayerName;
  severity: Severity;
  title: string;
  detail: string;
  start_sec: number;
  end_sec: number;
  capcut_tc_in: string;
  capcut_tc_out: string;
  capcut_action_recipe: string;
  metrics: Record<string, unknown>;
}

export interface InputMeta {
  filename: string;
  duration_sec: number;
  width: number;
  height: number;
  fps: number;
  is_vfr: boolean;
  codec: string;
  color_primaries: string;
  color_transfer: string;
  bitrate_mbps: number;
  platform_preset: PlatformPreset;
}

export interface AudioMetrics {
  has_audio: boolean;
  integrated_lufs: number | null;
  true_peak_dbtp: number | null;
  lra_lu: number | null;
  speech_to_bgm_snr_db: number | null;
}

export interface SafeZoneSummary {
  preset: PlatformPreset;
  caption_collision_count: number;
  face_collision_count: number;
  capcut_end_slate_detected: boolean;
  watermark_detected: boolean;
  internal_letterbox_detected?: boolean;
  trailing_defect_sec: number;
  loop_continuity_score: number;
  face_presence_ratio: number;
  ocr_coverage_ratio: number;
}

export interface OCRFrameObservation {
  time_sec: number;
  text: string;
  word_count: number;
  bbox_norm: BoundingBoxNorm;
  in_safe_zone: boolean;
}

export interface Layer1Report {
  status: ClearanceStatus;
  score: number;
  audio_metrics: AudioMetrics;
  safezone_summary: SafeZoneSummary;
  ocr_timeline: OCRFrameObservation[];
}

export interface ShotCut {
  time_sec: number;
  capcut_tc: string;
  strength: number;
  audio_synced: boolean;
}

export interface DeadAirSpan {
  start_sec: number;
  end_sec: number;
  duration_sec: number;
  capcut_tc_in: string;
  capcut_tc_out: string;
  is_intro: boolean;
}

export interface SensoryTimeseriesPoint {
  sec: number;
  subject_motion: number;
  camera_shake: number;
  controlled_zoom: number;
  cut_count: number;
  rms_dbfs: number;
  spectral_flux: number;
}

export interface Layer2Report {
  cuts_per_minute: number;
  shot_cuts: ShotCut[];
  dead_air_spans: DeadAirSpan[];
  cut_audio_sync_score: number;
  mean_subject_motion: number;
  mean_camera_shake: number;
  timeseries_1s: SensoryTimeseriesPoint[];
}

export interface WordToken {
  word: string;
  start_sec: number;
  end_sec: number;
  confidence: number;
}

export interface ASRReport {
  engine: string;
  is_speech_driven: boolean;
  detected_language?: string;
  word_count: number;
  speech_coverage_ratio: number;
  mean_wpm: number;
  speech_onset_sec: number | null;
  transcript_text: string;
  words: WordToken[];
}

export interface ProsodyReport {
  voiced_frame_ratio: number;
  median_f0_hz: number | null;
  pitch_std_semitones: number;
  prosody_score: number;
  expressiveness_label: "MONOTONE" | "NEUTRAL" | "EXPRESSIVE" | "NON_SPEECH";
  rhetorical_pauses: DeadAirSpan[];
}

export interface CognitiveWindow {
  sec: number;
  wpm: number;
  words_on_screen: number;
  new_ocr_wps: number;
  asr_ocr_sync: number;
  cli_score: number;
  load_band: "OPTIMAL" | "ELEVATED" | "OVERLOAD";
}

export interface CognitiveLoadReport {
  mean_cli: number;
  peak_cli: number;
  overload_seconds: number;
  max_words_on_screen: number;
  mean_asr_ocr_sync: number;
  windows_1s: CognitiveWindow[];
}

export interface OpenLoopSpan {
  loop_type: string;
  trigger_phrase: string;
  opened_at_sec: number;
  capcut_tc_in: string;
  resolved_at_sec: number | null;
}

export interface NarrativeReport {
  cohort_status: ClearanceStatus;
  cohort_score: number;
  inferred_3s_cohort_topics: string[];
  domain_token_count_0_5s: number;
  hook_score: number;
  hook_patterns_matched: string[];
  throat_clearing_detected: boolean;
  escalation_score: number;
  pivot_timestamps: number[];
  open_loops: OpenLoopSpan[];
  premature_payoff_detected: boolean;
  share_triggers: string[];
  save_triggers: string[];
}

export interface Layer3Report {
  asr: ASRReport;
  prosody: ProsodyReport;
  cognitive_load: CognitiveLoadReport;
  narrative: NarrativeReport;
}

export interface SaccadicCutJump {
  time_sec: number;
  capcut_tc: string;
  jump_height_pct: number;
  from_centroid: [number, number];
  to_centroid: [number, number];
}

export interface SurvivalCurvePoint {
  sec: number;
  capcut_tc: string;
  survival_pct: number;
  hazard_rate: number;
  d_kl_surprise: number;
  gaze_entropy: number;
  gaze_cx: number;
  gaze_cy: number;
}

export interface PsychophysicsReport {
  mean_gaze_entropy: number;
  gaze_lock_score: number;
  saccadic_jumps: SaccadicCutJump[];
  mean_d_kl_surprise: number;
  habituation_decay_seconds: number;
  av_mutual_corr_rho: number;
  av_optimal_lag_ms: number;
  av_coherence_score: number;
  bits_per_pixel: number;
  temporal_micro_entropy: number;
  originality_score: number;
  thumbstop_3s_pct: number;
  predicted_apv_pct: number;
  required_apv_pct: number;
  apv_margin_pct: number;
  dropoff_cliff_sec: number;
  dropoff_cliff_tc: string;
  dropoff_cliff_drop_pct: number;
  dropoff_cliff_reason: string;
  algorithmic_verdict: AlgorithmicVerdict;
  verdict_gap_summary: string;
  plain_verdict_summary?: string;
  ghosting_risk_flags: string[];
  survival_curve_1s: SurvivalCurvePoint[];
}

export interface ClearanceBadge {
  status: ClearanceStatus;
  score: number;
  summary: string;
}

export interface RetentionRiskPoint {
  sec: number;
  capcut_tc: string;
  risk_score: number;
  dominant_factor: string;
}

export interface RuntimeTelemetry {
  wall_time_sec: number;
  peak_rss_mb: number;
}

export interface FlightReportJSON {
  schema_version: string;
  input_meta: InputMeta;
  content_archetype: ContentArchetype;
  hygiene_clearance: ClearanceBadge;
  cohort_clearance: ClearanceBadge;
  retention_clearance: ClearanceBadge;
  layer1_hygiene: Layer1Report;
  layer2_sensory: Layer2Report;
  layer3_cognitive: Layer3Report;
  layer4_psychophysics: PsychophysicsReport;
  retention_risk_curve_1s: RetentionRiskPoint[];
  diagnostics: DiagnosticEvent[];
  runtime_telemetry: RuntimeTelemetry;
}

export interface JobSummary {
  job_id: string;
  filename: string;
  preset: PlatformPreset;
  source: "upload" | "local" | "folder_watch" | "represet";
  status: "queued" | "running" | "completed" | "failed";
  progress_pct: number;
  stage: string;
  stage_message: string;
  created_at: number;
  archetype: ContentArchetype | null;
  clearances: {
    hygiene: { status: ClearanceStatus; score: number };
    cohort: { status: ClearanceStatus; score: number };
    retention: { status: ClearanceStatus; score: number };
  } | null;
  error: string | null;
}

export type CouncilModel =
  | "gemini-4-hydrogen"
  | "gemini-3.8-flash"
  | "gemini-3.5-flash-lite";
export type CouncilPlatform = "tiktok" | "reels" | "shorts" | "capcut";
export type CouncilThinkingLevel = "HIGH" | "MEDIUM";

export interface AlgorithmLever {
  name: string;
  score_0_100: number;
  verdict: string;
}

export interface AlgorithmSeat {
  distribution_gate:
    | "NO_GO"
    | "200_VIEW_JAIL"
    | "NICHE_PUSH"
    | "BREAKOUT_CANDIDATE";
  platform_target: string;
  summary: string;
  levers: AlgorithmLever[];
  suppression_risks: string[];
}

export interface AudioForensicItem {
  metric_cited: string;
  status: "PASS" | "WARN" | "FAIL";
  finding: string;
  capcut_param_fix: string;
}

export interface TimelineForensicItem {
  start_sec: number;
  end_sec: number;
  metric_cited: string;
  finding: string;
  capcut_param_fix: string;
}

export interface EngineerSeat {
  audio_mix_forensics: AudioForensicItem[];
  pacing_and_rhythm_audit: TimelineForensicItem[];
  visual_safezone_compliance: TimelineForensicItem[];
}

export interface DoomscrollerThought {
  timestamp_sec: number;
  thought: string;
  swipe_risk: "LOW" | "MEDIUM" | "CRITICAL";
}

export interface RewrittenHook {
  angle: string;
  spoken_line: string;
  on_screen_text: string;
  visual_direction: string;
}

export interface ViewerSeat {
  doomscroller_monologue: DoomscrollerThought[];
  rewritten_hooks: RewrittenHook[];
}

export type CutOrderPriority = "P0_BLOCKER" | "P1_HIGH" | "P2_POLISH";
export type CutOrderCommand =
  | "DELETE"
  | "TRIM"
  | "RE_RECORD"
  | "REPLACE_BROLL"
  | "SPEED_RAMP"
  | "PUNCH_IN"
  | "RE_FRAME"
  | "FIX_AUDIO"
  | "MOVE_CAPTION";
export type CutOrderLayer = "visual" | "audio" | "pacing" | "caption" | "hook";

export interface CutOrder {
  id: string;
  priority: CutOrderPriority;
  command: CutOrderCommand;
  target_layer: CutOrderLayer;
  start_sec: number;
  end_sec: number;
  title: string;
  why_it_hurts: string;
  exact_capcut_action: string;
}

export interface CouncilAuditResult {
  clearance_status: "NO_GO" | "CAUTION" | "CLEARED";
  clearance_headline: string;
  overall_publish_score: number;
  algorithm_seat: AlgorithmSeat;
  engineer_seat: EngineerSeat;
  viewer_seat: ViewerSeat;
  cut_orders: CutOrder[];
}

export interface JobDetail extends JobSummary {
  media_url: string;
  report: FlightReportJSON | null;
  ai_council: CouncilAuditResult | null;
}

export interface HealthResponse {
  status: string;
  rss_mb: number;
  watch_dir: string | null;
  watch_preset: PlatformPreset;
  active_job_id: string | null;
  job_count: number;
  frontend_built: boolean;
}

export interface ProgressBannerState {
  job_id: string;
  filename: string;
  stage: string;
  progress_pct: number;
  message: string;
}
