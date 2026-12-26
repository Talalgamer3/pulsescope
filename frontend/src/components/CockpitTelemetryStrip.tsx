import React from "react";
import type { FlightReportJSON } from "../types/flight";
import { formatShortSec } from "../utils/timecode";

interface CockpitTelemetryStripProps {
  report: FlightReportJSON;
}

type Tone = "pass" | "warn" | "fail" | "neutral";

export const CockpitTelemetryStrip: React.FC<CockpitTelemetryStripProps> = ({
  report,
}) => {
  const audio = report.layer1_hygiene.audio_metrics;
  const sz = report.layer1_hygiene.safezone_summary;
  const l2 = report.layer2_sensory;
  const l4 = report.layer4_psychophysics;
  const isSpeech = report.layer3_cognitive.asr.is_speech_driven;

  // 1. LUFS
  const lufs = audio.integrated_lufs;
  const lufsText = !audio.has_audio || lufs === null ? "MUTE" : `${lufs.toFixed(1)}`;
  const lufsTone: Tone =
    !audio.has_audio || lufs === null
      ? "warn"
      : lufs >= -16.5 && lufs <= -9.5
        ? "pass"
        : lufs >= -21.0 && lufs <= -8.0
          ? "warn"
          : "fail";

  // 2. Vocal SNR
  const snr = audio.speech_to_bgm_snr_db;
  const snrText = !audio.has_audio || snr === null ? "N/A" : `${snr >= 0 ? "+" : ""}${snr.toFixed(1)} dB`;
  const snrTone: Tone =
    !audio.has_audio || snr === null || !isSpeech
      ? "neutral"
      : snr >= 6.0
        ? "pass"
        : snr >= 0.0
          ? "warn"
          : "fail";

  // 3. Cuts / Dur
  const cutsText = `${l2.shot_cuts.length} / ${formatShortSec(report.input_meta.duration_sec)}`;

  // 4. Beat Sync
  const syncVal = Math.round(l2.cut_audio_sync_score);
  const syncTone: Tone =
    l2.shot_cuts.length === 0
      ? "neutral"
      : syncVal >= 70
        ? "pass"
        : syncVal >= 45
          ? "warn"
          : "fail";

  // 5. 3s Survival
  const surv = l4 ? Math.round(l4.thumbstop_3s_pct) : null;
  const survTone: Tone =
    surv === null ? "neutral" : surv >= 80 ? "pass" : surv >= 65 ? "warn" : "fail";

  // 6. Safe-Zone Hits
  const hits = sz.caption_collision_count + sz.face_collision_count;
  const hitsTone: Tone = hits === 0 ? "pass" : hits === 1 ? "warn" : "fail";

  const cells: Array<{ label: string; value: string; tone: Tone }> = [
    { label: "LUFS", value: lufsText, tone: lufsTone },
    { label: "Vocal SNR", value: snrText, tone: snrTone },
    { label: "Cuts / Dur", value: cutsText, tone: "neutral" },
    { label: "Beat Sync", value: `${syncVal}%`, tone: syncTone },
    { label: "3s Survival", value: surv !== null ? `${surv}%` : "N/A", tone: survTone },
    { label: "Safe-Zone Hits", value: String(hits), tone: hitsTone },
  ];

  return (
    <div className="cockpit-strip" aria-label="Layer 1 to 4 Instrument Telemetry">
      {cells.map((c) => (
        <div key={c.label} className="cockpit-cell">
          <span className="cockpit-label">{c.label}</span>
          <span className={`cockpit-val cockpit-${c.tone}`}>{c.value}</span>
        </div>
      ))}
    </div>
  );
};
