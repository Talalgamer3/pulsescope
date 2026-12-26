import React from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert, Sparkles } from "lucide-react";
import type { CouncilAuditResult, FlightReportJSON } from "../types/flight";
import { formatShortSec } from "../utils/timecode";

interface ClearanceStripProps {
  report: FlightReportJSON;
  aiCouncil: CouncilAuditResult | null;
  onJumpToCliff: (sec: number) => void;
}

const GATE_LABELS: Record<string, string> = {
  NO_GO: "NO-GO",
  "200_VIEW_JAIL": "200-VIEW JAIL",
  NICHE_PUSH: "NICHE PUSH",
  BREAKOUT_CANDIDATE: "BREAKOUT",
};

export const ClearanceStrip: React.FC<ClearanceStripProps> = ({
  report,
  aiCouncil,
  onJumpToCliff,
}) => {
  const nar = report.layer3_cognitive.narrative;
  const psy = report.layer4_psychophysics;

  const detBlockers = report.diagnostics.filter(
    (d) => d.severity === "CRITICAL" || d.severity === "HIGH"
  ).length;
  const aiBlockers = aiCouncil
    ? aiCouncil.cut_orders.filter((c) => c.priority === "P0_BLOCKER").length
    : 0;

  let statusClass: "PASS" | "WARN" | "FAIL" = "PASS";
  let gateTitle = "CLEARED FOR POST";
  let headline =
    psy?.plain_verdict_summary ||
    report.retention_clearance.summary ||
    "Deterministic Layer 1–4 checks look clean.";

  if (aiCouncil) {
    if (aiCouncil.clearance_status === "NO_GO") {
      statusClass = "FAIL";
      gateTitle = aiBlockers > 0 ? `NO-GO: ${aiBlockers} Blocker${aiBlockers > 1 ? "s" : ""}` : "NO-GO: DO NOT POST";
    } else if (aiCouncil.clearance_status === "CAUTION") {
      statusClass = "WARN";
      gateTitle = aiBlockers > 0 ? `CAUTION: ${aiBlockers} Blocker${aiBlockers > 1 ? "s" : ""}` : "CAUTION: FIX BEFORE POST";
    } else {
      statusClass = "PASS";
      gateTitle = "CLEARED FOR POST";
    }
    headline = aiCouncil.clearance_headline;
  } else {
    const anyFail =
      report.hygiene_clearance.status === "FAIL" ||
      report.cohort_clearance.status === "FAIL" ||
      report.retention_clearance.status === "FAIL";
    const anyWarn =
      report.hygiene_clearance.status === "WARN" ||
      report.cohort_clearance.status === "WARN" ||
      report.retention_clearance.status === "WARN";

    if (anyFail || detBlockers > 0) {
      statusClass = anyFail ? "FAIL" : "WARN";
      gateTitle = anyFail
        ? `NO-GO: ${detBlockers || 1} Blocker${detBlockers > 1 ? "s" : ""}`
        : `CAUTION: ${detBlockers} Fix${detBlockers > 1 ? "es" : ""}`;
    } else if (anyWarn) {
      statusClass = "WARN";
      gateTitle = "CAUTION: POLISH ITEMS";
    }
  }

  return (
    <section
      className={`clearance-banner clearance-${statusClass}`}
      aria-label="Pre-Publish Flight Clearance"
    >
      <div className="clearance-main">
        <span className={`clearance-gate-pill status-${statusClass}`}>
          {statusClass === "PASS" ? (
            <CheckCircle2 size={13} strokeWidth={2.2} />
          ) : statusClass === "WARN" ? (
            <AlertTriangle size={13} strokeWidth={2.2} />
          ) : (
            <ShieldAlert size={13} strokeWidth={2.2} />
          )}
          {gateTitle}
        </span>

        {aiCouncil && (
          <>
            <span className="clearance-score-pill">
              Score {aiCouncil.overall_publish_score}/100
            </span>
            <span className="clearance-algo-pill">
              <Sparkles size={11} />
              {GATE_LABELS[aiCouncil.algorithm_seat.distribution_gate] ??
                aiCouncil.algorithm_seat.distribution_gate}
            </span>
          </>
        )}

        <p className="clearance-headline" title={headline}>
          {headline}
        </p>
      </div>

      <div className="clearance-meta">
        {nar.inferred_3s_cohort_topics.slice(0, 3).map((topic) => (
          <span key={topic} className="topic-chip">
            {topic}
          </span>
        ))}
        {psy && (
          <button
            type="button"
            className="btn btn-compact"
            onClick={() => onJumpToCliff(psy.dropoff_cliff_sec)}
            title="Jump to steepest Weibull drop-off cliff"
          >
            Cliff @ {formatShortSec(psy.dropoff_cliff_sec)}
          </button>
        )}
      </div>
    </section>
  );
};
