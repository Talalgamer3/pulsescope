import type {
  CutOrder,
  DiagnosticEvent,
  FlightReportJSON,
} from "../../types/flight";

export interface MomentInsight {
  sec: number;
  retentionPct: number;
  riskScore: number;
  riskLabel: "Strong Hold" | "Watch Zone" | "Swipe Risk";
  audioDbfs: number | null;
  noveltyLabel: "Fresh" | "Steady" | "Stagnant";
  inDeadAir: boolean;
  nearbyCutSynced: boolean | null;
  activeIssueTitle: string | null;
  activeCutOrderTitle: string | null;
}

export interface TelemetrySampler {
  duration: number;
  requiredApvNorm: number;
  dropoffCliffU: number;
  dropoffCliffSec: number;
  dropoffCliffDropPct: number;
  sampleRetention: (u: number) => number;
  sampleRisk: (u: number) => number;
  sampleSurprise: (u: number) => number;
  sampleGazeLock: (u: number) => number;
  sampleAudioEnergy: (u: number) => number;
  sampleMotionEnergy: (u: number) => number;
  sampleCognitiveLoad: (u: number) => number;
  elevationAt: (u: number, zNorm: number, maxH: number) => number;
  getMomentInsight: (
    sec: number,
    cutOrders: CutOrder[],
    diagnostics: DiagnosticEvent[]
  ) => MomentInsight;
}

function sampleLinear(arr: number[], u: number): number {
  if (arr.length === 0) return 0;
  if (arr.length === 1) return arr[0];
  const clamped = Math.max(0, Math.min(1, u));
  const f = clamped * (arr.length - 1);
  const i0 = Math.floor(f);
  const i1 = Math.min(arr.length - 1, i0 + 1);
  const t = f - i0;
  // Smoothstep interpolation for sculptural, non-jagged terrain slopes
  const st = t * t * (3 - 2 * t);
  return arr[i0] * (1 - st) + arr[i1] * st;
}

export function createTelemetrySampler(report: FlightReportJSON): TelemetrySampler {
  const duration = Math.max(0.5, report.input_meta.duration_sec || 1);
  const psy = report.layer4_psychophysics;
  const sensory = report.layer2_sensory?.timeseries_1s ?? [];
  const cogWindows = report.layer3_cognitive?.cognitive_load?.windows_1s ?? [];

  const survivalPts = psy?.survival_curve_1s ?? [];
  const curveNorm =
    survivalPts.length > 0
      ? [1.0, ...survivalPts.map((p) => Math.max(0.05, Math.min(1.0, p.survival_pct / 100)))]
      : [1.0, 0.86, 0.74, 0.65];

  const riskPts = report.retention_risk_curve_1s ?? [];
  const riskNorm =
    riskPts.length > 0
      ? riskPts.map((p) => Math.max(0, Math.min(1, p.risk_score / 100)))
      : [0.15, 0.15];

  const surpriseNorm =
    survivalPts.length > 0
      ? [
          0.65,
          ...survivalPts.map((p) =>
            Math.max(0, Math.min(1, (p.d_kl_surprise ?? 0) / 1.4))
          ),
        ]
      : [0.5, 0.5];

  const gazeLockNorm =
    survivalPts.length > 0
      ? [
          0.75,
          ...survivalPts.map((p) => {
            // Lower gaze entropy = tighter focus lock (typical range 2.0..6.5)
            const ent = p.gaze_entropy ?? 4.0;
            return Math.max(0.1, Math.min(1.0, 1.0 - (ent - 2.0) / 5.0));
          }),
        ]
      : [0.7, 0.7];

  const audioNorm =
    sensory.length > 0
      ? sensory.map((p) => {
          // Map -50 dBFS .. -6 dBFS -> 0..1
          const db = Number.isFinite(p.rms_dbfs) ? p.rms_dbfs : -45;
          return Math.max(0.03, Math.min(1.0, (db + 50) / 44));
        })
      : [0.35, 0.35];

  const audioRawDb = sensory.map((p) => (Number.isFinite(p.rms_dbfs) ? p.rms_dbfs : -45));

  const motionNorm =
    sensory.length > 0
      ? sensory.map((p) => Math.max(0.0, Math.min(1.0, (p.subject_motion ?? 0) / 14)))
      : [0.3, 0.3];

  const cliNorm =
    cogWindows.length > 0
      ? cogWindows.map((w) => Math.max(0.0, Math.min(1.0, (w.cli_score ?? 0) / 100)))
      : [0.25, 0.25];

  const requiredApvNorm = Math.max(
    0.15,
    Math.min(0.95, (psy?.required_apv_pct ?? 58) / 100)
  );
  const dropoffCliffSec = psy?.dropoff_cliff_sec ?? 0;
  const dropoffCliffU = Math.max(0, Math.min(1, (dropoffCliffSec + 0.5) / duration));
  const dropoffCliffDropPct = psy?.dropoff_cliff_drop_pct ?? 0;

  const sampleRetention = (u: number) => sampleLinear(curveNorm, u);
  const sampleRisk = (u: number) => sampleLinear(riskNorm, u);
  const sampleSurprise = (u: number) => sampleLinear(surpriseNorm, u);
  const sampleGazeLock = (u: number) => sampleLinear(gazeLockNorm, u);
  const sampleAudioEnergy = (u: number) => sampleLinear(audioNorm, u);
  const sampleMotionEnergy = (u: number) => sampleLinear(motionNorm, u);
  const sampleCognitiveLoad = (u: number) => sampleLinear(cliNorm, u);

  /**
   * Sculptural 3D height function:
   * - Center spine (zNorm = 0) carries true Viewer Retention elevation.
   * - Front flank (zNorm > 0) subtly swells with Visual Novelty & Motion energy.
   * - Rear flank (zNorm < 0) subtly reflects Focus Lock & Cognitive Calm.
   * - High risk carves dramatic topographic valleys.
   */
  const elevationAt = (u: number, zNorm: number, maxH: number): number => {
    const ret = sampleRetention(u);
    const risk = sampleRisk(u);
    const surprise = sampleSurprise(u);
    const motion = sampleMotionEnergy(u);
    const gaze = sampleGazeLock(u);

    const zAbs = Math.min(1, Math.abs(zNorm));
    // Sculpted plateau-to-slope ridge profile
    const ridgeEnvelope = 0.64 + 0.36 * Math.cos(zAbs * Math.PI * 0.48);

    // Subtle organic micro-topography on flanks from real telemetry
    const frontAccent = Math.max(0, zNorm) * (surprise * 0.22 + motion * 0.14);
    const backAccent = Math.max(0, -zNorm) * (gaze * 0.16);
    const valleyCarve = risk * 0.34 * (0.7 + 0.3 * (1 - zAbs));

    const raw = (ret * maxH + frontAccent + backAccent - valleyCarve) * ridgeEnvelope;
    return Math.max(0.14, raw);
  };

  const getMomentInsight = (
    sec: number,
    cutOrders: CutOrder[],
    diagnostics: DiagnosticEvent[]
  ): MomentInsight => {
    const clampedSec = Math.max(0, Math.min(duration, sec));
    const u = clampedSec / duration;
    const retentionPct = Math.round(sampleRetention(u) * 100);
    const riskScore = Math.round(sampleRisk(u) * 100);
    const riskLabel: MomentInsight["riskLabel"] =
      riskScore >= 52 || retentionPct < 45
        ? "Swipe Risk"
        : riskScore >= 28 || retentionPct < 70
          ? "Watch Zone"
          : "Strong Hold";

    const audioDbfs =
      audioRawDb.length > 0 ? Math.round(sampleLinear(audioRawDb, u)) : null;

    const surpriseVal = sampleSurprise(u);
    const noveltyLabel: MomentInsight["noveltyLabel"] =
      surpriseVal >= 0.45 ? "Fresh" : surpriseVal >= 0.18 ? "Steady" : "Stagnant";

    const inDeadAir = (report.layer2_sensory?.dead_air_spans ?? []).some(
      (span) => clampedSec >= span.start_sec && clampedSec <= span.end_sec
    );

    const nearbyCut = (report.layer2_sensory?.shot_cuts ?? []).find(
      (c) => Math.abs(c.time_sec - clampedSec) <= 0.45
    );
    const nearbyCutSynced = nearbyCut ? nearbyCut.audio_synced : null;

    const activeOrder = cutOrders.find(
      (o) => clampedSec >= o.start_sec - 0.35 && clampedSec <= o.end_sec + 0.35
    );

    const activeDiag = diagnostics.find(
      (d) => clampedSec >= d.start_sec - 0.35 && clampedSec <= d.end_sec + 0.35
    );

    return {
      sec: clampedSec,
      retentionPct,
      riskScore,
      riskLabel,
      audioDbfs,
      noveltyLabel,
      inDeadAir,
      nearbyCutSynced,
      activeIssueTitle: activeDiag ? activeDiag.title : null,
      activeCutOrderTitle: activeOrder ? `[${activeOrder.command}] ${activeOrder.title}` : null,
    };
  };

  return {
    duration,
    requiredApvNorm,
    dropoffCliffU,
    dropoffCliffSec,
    dropoffCliffDropPct,
    sampleRetention,
    sampleRisk,
    sampleSurprise,
    sampleGazeLock,
    sampleAudioEnergy,
    sampleMotionEnergy,
    sampleCognitiveLoad,
    elevationAt,
    getMomentInsight,
  };
}
