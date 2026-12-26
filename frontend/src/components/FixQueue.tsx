import React, { useMemo, useState } from "react";
import {
  Activity,
  AlertOctagon,
  Check,
  CheckCircle2,
  Copy,
  Crosshair,
  Flame,
  Gavel,
  Loader2,
  ShieldAlert,
  Sparkles,
  Wrench,
} from "lucide-react";
import type {
  CouncilAuditResult,
  CutOrder,
  CutOrderPriority,
  DiagnosticEvent,
  FlightReportJSON,
  Severity,
} from "../types/flight";
import { formatShortRange, formatShortSec } from "../utils/timecode";

export type CouncilTab = "cut_orders" | "algorithm" | "engineer" | "viewer";

interface FixQueueProps {
  report: FlightReportJSON;
  selectedKey: string | null;
  onSelectDiagnostic: (ev: DiagnosticEvent, key: string) => void;
  aiCouncil: CouncilAuditResult | null;
  isCouncilRunning: boolean;
  councilProgressMsg: string | null;
  activeTab: CouncilTab;
  onChangeTab: (tab: CouncilTab) => void;
  selectedCutOrderId: string | null;
  onSelectCutOrder: (order: CutOrder) => void;
  onSeekToSecond: (sec: number) => void;
  canRunCouncil: boolean;
  onRunCouncil: () => void;
}

type FilterKey = "all" | "must_fix" | "polish";

export function diagnosticKey(ev: DiagnosticEvent, idx: number): string {
  return `${ev.code}-${ev.start_sec}-${ev.end_sec}-${idx}`;
}

function impactBadge(sev: Severity): { label: string; cls: string } {
  if (sev === "CRITICAL" || sev === "HIGH") {
    return { label: "Fix First", cls: "impact-high" };
  }
  if (sev === "INFO") {
    return { label: "Strength", cls: "impact-good" };
  }
  return { label: "Polish", cls: "impact-med" };
}

function priorityBadge(p: CutOrderPriority): { label: string; cls: string } {
  if (p === "P0_BLOCKER") return { label: "P0 BLOCKER", cls: "impact-high" };
  if (p === "P1_HIGH") return { label: "P1 HIGH", cls: "impact-med" };
  return { label: "P2 POLISH", cls: "impact-good" };
}

const GATE_LABELS: Record<string, { label: string; cls: string }> = {
  NO_GO: { label: "NO-GO · SUPPRESSED", cls: "status-FAIL" },
  "200_VIEW_JAIL": { label: "200-VIEW JAIL", cls: "status-WARN" },
  NICHE_PUSH: { label: "NICHE PUSH", cls: "status-PASS" },
  BREAKOUT_CANDIDATE: { label: "BREAKOUT CANDIDATE", cls: "status-PASS" },
};

export const FixQueue: React.FC<FixQueueProps> = ({
  report,
  selectedKey,
  onSelectDiagnostic,
  aiCouncil,
  isCouncilRunning,
  councilProgressMsg,
  activeTab,
  onChangeTab,
  selectedCutOrderId,
  onSelectCutOrder,
  onSeekToSecond,
  canRunCouncil,
  onRunCouncil,
}) => {
  const [filter, setFilter] = useState<FilterKey>("all");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const indexed = useMemo(
    () => report.diagnostics.map((ev, idx) => ({ ev, key: diagnosticKey(ev, idx) })),
    [report.diagnostics]
  );

  const counts = useMemo(
    () => ({
      all: indexed.length,
      must_fix: indexed.filter(
        ({ ev }) => ev.severity === "CRITICAL" || ev.severity === "HIGH"
      ).length,
      polish: indexed.filter(
        ({ ev }) => ev.severity === "WARN" || ev.severity === "MEDIUM"
      ).length,
    }),
    [indexed]
  );

  const filtered = useMemo(() => {
    if (filter === "all") return indexed;
    if (filter === "must_fix") {
      return indexed.filter(
        ({ ev }) => ev.severity === "CRITICAL" || ev.severity === "HIGH"
      );
    }
    return indexed.filter(
      ({ ev }) => ev.severity === "WARN" || ev.severity === "MEDIUM"
    );
  }, [indexed, filter]);

  const handleCopy = async (e: React.MouseEvent, text: string, key: string) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((cur) => (cur === key ? null : cur)), 1500);
    } catch {
      // Clipboard restricted
    }
  };

  // =========================================================================
  // VIEW A: 4-Tab Pre-Publish Council Dossier (when AI Council has run)
  // =========================================================================
  if (aiCouncil) {
    const gateInfo = GATE_LABELS[aiCouncil.algorithm_seat.distribution_gate] ?? {
      label: aiCouncil.algorithm_seat.distribution_gate,
      cls: "status-WARN",
    };

    return (
      <section className="fix-queue-panel" aria-label="3-Seat Pre-Publish Council Dossier">
        <div className="fix-queue-header">
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <h2 className="fix-queue-title">Pre-Publish Council Dossier</h2>
            {isCouncilRunning && (
              <span className="council-live-pill">
                <Loader2 size={11} className="spin-icon" />
                {councilProgressMsg || "Updating..."}
              </span>
            )}
          </div>

          <div className="filter-tabs" role="tablist" aria-label="Council Seats">
            {(
              [
                ["cut_orders", `Cut Orders (${aiCouncil.cut_orders.length})`, Gavel],
                ["algorithm", "Algorithm", Activity],
                ["engineer", "Engineer", Wrench],
                ["viewer", "Viewer & Hooks", Flame],
              ] as const
            ).map(([tabKey, label, Icon]) => (
              <button
                key={tabKey}
                type="button"
                role="tab"
                aria-selected={activeTab === tabKey}
                className={`filter-tab council-tab-btn ${activeTab === tabKey ? "active" : ""}`}
                onClick={() => onChangeTab(tabKey)}
              >
                <Icon size={11} />
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="fix-queue-scroll">
          {activeTab === "cut_orders" && (
            <>
              {aiCouncil.cut_orders.length === 0 ? (
                <div className="council-empty-pass">
                  <CheckCircle2 size={20} />
                  <strong>Zero mandatory cut orders issued.</strong>
                </div>
              ) : (
                aiCouncil.cut_orders.map((order) => {
                  const isSelected = selectedCutOrderId === order.id;
                  const pBadge = priorityBadge(order.priority);
                  const copyKey = `cut-${order.id}`;
                  return (
                    <article
                      key={order.id}
                      className={`fix-card ${isSelected ? "selected" : ""}`}
                      onClick={() => onSelectCutOrder(order)}
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          onSelectCutOrder(order);
                        }
                      }}
                    >
                      <div className="fix-card-top">
                        <div className="fix-card-badges">
                          <span className={`impact-badge ${pBadge.cls}`}>{pBadge.label}</span>
                          <span className="command-pill">{order.command}</span>
                          <span className="layer-pill">{order.target_layer}</span>
                          <span className="tc-pill">
                            {formatShortRange(order.start_sec, order.end_sec)}
                          </span>
                        </div>
                        <span
                          style={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: "4px",
                            fontSize: "11.5px",
                            color: isSelected
                              ? "var(--accent-terracotta-active)"
                              : "var(--ink-tertiary)",
                            fontWeight: 500,
                          }}
                        >
                          <Crosshair size={12} />
                          Seek
                        </span>
                      </div>

                      <h3 className="fix-card-heading">{order.title}</h3>
                      <p className="fix-card-detail">{order.why_it_hurts}</p>

                      <div className="capcut-recipe-box">
                        <div>
                          <span className="capcut-recipe-label">Exact CapCut Action</span>
                          <p className="capcut-recipe-text">{order.exact_capcut_action}</p>
                        </div>
                        <button
                          type="button"
                          className="btn btn-compact"
                          onClick={(e) => handleCopy(e, order.exact_capcut_action, copyKey)}
                          title="Copy CapCut action"
                        >
                          {copiedKey === copyKey ? <Check size={12} /> : <Copy size={12} />}
                          {copiedKey === copyKey ? "Copied" : "Copy"}
                        </button>
                      </div>
                    </article>
                  );
                })
              )}
            </>
          )}

          {activeTab === "algorithm" && (
            <div className="council-tab-stack">
              <div className="council-seat-card">
                <div className="fix-card-top">
                  <strong style={{ fontSize: "13px" }}>
                    Seat 1 · {aiCouncil.algorithm_seat.platform_target} Distribution Gate
                  </strong>
                  <span className={`status-pill ${gateInfo.cls}`}>{gateInfo.label}</span>
                </div>
                <p className="fix-card-detail" style={{ marginTop: "6px" }}>
                  {aiCouncil.algorithm_seat.summary}
                </p>
              </div>

              <div className="lever-grid">
                {aiCouncil.algorithm_seat.levers.map((lever) => {
                  const tone =
                    lever.score_0_100 >= 75
                      ? "var(--status-pass)"
                      : lever.score_0_100 >= 50
                        ? "var(--accent-terracotta)"
                        : "var(--status-fail)";
                  return (
                    <div key={lever.name} className="council-seat-card">
                      <div className="fix-card-top">
                        <strong style={{ fontSize: "12.5px" }}>{lever.name}</strong>
                        <span className="tc-pill">{lever.score_0_100}/100</span>
                      </div>
                      <div className="lever-bar-track">
                        <div
                          className="lever-bar-fill"
                          style={{ width: `${lever.score_0_100}%`, background: tone }}
                        />
                      </div>
                      <p className="fix-card-detail" style={{ marginTop: "6px" }}>
                        {lever.verdict}
                      </p>
                    </div>
                  );
                })}
              </div>

              {aiCouncil.algorithm_seat.suppression_risks.length > 0 && (
                <div className="council-seat-card">
                  <div className="fix-card-top" style={{ marginBottom: "6px" }}>
                    <strong style={{ fontSize: "12.5px", color: "var(--status-fail)" }}>
                      <ShieldAlert size={13} style={{ verticalAlign: "-2px", marginRight: "5px" }} />
                      Platform Suppression Risks
                    </strong>
                  </div>
                  <ul className="suppression-list">
                    {aiCouncil.algorithm_seat.suppression_risks.map((risk, i) => (
                      <li key={i}>{risk}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {activeTab === "engineer" && (
            <div className="council-tab-stack">
              <div className="engineer-section-label">Audio &amp; Mix Forensics</div>
              {aiCouncil.engineer_seat.audio_mix_forensics.map((item, idx) => (
                <article key={`aud-${idx}`} className="council-seat-card">
                  <div className="fix-card-top">
                    <span className="metric-cited-pill">{item.metric_cited}</span>
                    <span className={`status-pill status-${item.status}`}>{item.status}</span>
                  </div>
                  <p className="fix-card-detail" style={{ margin: "6px 0 8px" }}>
                    {item.finding}
                  </p>
                  <div className="capcut-recipe-box">
                    <div>
                      <span className="capcut-recipe-label">CapCut Parameter Order</span>
                      <p className="capcut-recipe-text">{item.capcut_param_fix}</p>
                    </div>
                    <button
                      type="button"
                      className="btn btn-compact"
                      onClick={(e) => handleCopy(e, item.capcut_param_fix, `eng-a-${idx}`)}
                    >
                      {copiedKey === `eng-a-${idx}` ? <Check size={12} /> : <Copy size={12} />}
                    </button>
                  </div>
                </article>
              ))}

              <div className="engineer-section-label">Pacing &amp; Rhythm Audit</div>
              {aiCouncil.engineer_seat.pacing_and_rhythm_audit.map((item, idx) => (
                <article
                  key={`pac-${idx}`}
                  className="council-seat-card clickable-card"
                  onClick={() => onSeekToSecond(item.start_sec)}
                >
                  <div className="fix-card-top">
                    <span className="metric-cited-pill">{item.metric_cited}</span>
                    <span className="tc-pill">
                      {formatShortRange(item.start_sec, item.end_sec)}
                    </span>
                  </div>
                  <p className="fix-card-detail" style={{ margin: "6px 0 8px" }}>
                    {item.finding}
                  </p>
                  <div className="capcut-recipe-box">
                    <div>
                      <span className="capcut-recipe-label">CapCut Parameter Order</span>
                      <p className="capcut-recipe-text">{item.capcut_param_fix}</p>
                    </div>
                  </div>
                </article>
              ))}

              <div className="engineer-section-label">Visual Safe-Zone Compliance</div>
              {aiCouncil.engineer_seat.visual_safezone_compliance.map((item, idx) => (
                <article
                  key={`sz-${idx}`}
                  className="council-seat-card clickable-card"
                  onClick={() => onSeekToSecond(item.start_sec)}
                >
                  <div className="fix-card-top">
                    <span className="metric-cited-pill">{item.metric_cited}</span>
                    <span className="tc-pill">
                      {formatShortRange(item.start_sec, item.end_sec)}
                    </span>
                  </div>
                  <p className="fix-card-detail" style={{ margin: "6px 0 8px" }}>
                    {item.finding}
                  </p>
                  <div className="capcut-recipe-box">
                    <div>
                      <span className="capcut-recipe-label">CapCut Parameter Order</span>
                      <p className="capcut-recipe-text">{item.capcut_param_fix}</p>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}

          {activeTab === "viewer" && (
            <div className="council-tab-stack">
              <div className="engineer-section-label">11 PM Doomscroller Monologue</div>
              {aiCouncil.viewer_seat.doomscroller_monologue.map((m, idx) => {
                const riskCls =
                  m.swipe_risk === "CRITICAL"
                    ? "status-FAIL"
                    : m.swipe_risk === "MEDIUM"
                      ? "status-WARN"
                      : "status-PASS";
                return (
                  <article
                    key={`mono-${idx}`}
                    className="council-seat-card clickable-card"
                    onClick={() => onSeekToSecond(m.timestamp_sec)}
                  >
                    <div className="fix-card-top">
                      <span className="tc-pill">{formatShortSec(m.timestamp_sec)}</span>
                      <span className={`status-pill ${riskCls}`}>
                        {m.swipe_risk === "CRITICAL" && <AlertOctagon size={11} />}
                        {m.swipe_risk} SWIPE RISK
                      </span>
                    </div>
                    <p className="doom-thought">&ldquo;{m.thought}&rdquo;</p>
                  </article>
                );
              })}

              <div className="engineer-section-label">3 Rewritten Hooks (Topic-Grounded)</div>
              {aiCouncil.viewer_seat.rewritten_hooks.map((hook, idx) => {
                const hkKey = `hook-${idx}`;
                const copyText = `Angle: ${hook.angle}\nSpoken (0-3s): ${hook.spoken_line}\nOn-Screen Text: ${hook.on_screen_text}\nVisual: ${hook.visual_direction}`;
                return (
                  <article key={hkKey} className="council-seat-card">
                    <div className="fix-card-top">
                      <span className="impact-badge impact-ai">{hook.angle}</span>
                      <button
                        type="button"
                        className="btn btn-compact"
                        onClick={(e) => handleCopy(e, copyText, hkKey)}
                      >
                        {copiedKey === hkKey ? <Check size={12} /> : <Copy size={12} />}
                        {copiedKey === hkKey ? "Copied" : "Copy Hook"}
                      </button>
                    </div>
                    <div className="hook-field">
                      <span className="capcut-recipe-label">Spoken Line (0–3s)</span>
                      <p className="hook-spoken">&ldquo;{hook.spoken_line}&rdquo;</p>
                    </div>
                    <div className="capcut-recipe-box" style={{ marginTop: "6px" }}>
                      <div>
                        <span className="capcut-recipe-label">On-Screen Text (Max 7 Words)</span>
                        <p className="capcut-recipe-text">
                          <strong>{hook.on_screen_text}</strong>
                        </p>
                        <p className="fix-card-detail" style={{ marginTop: "4px" }}>
                          Visual: {hook.visual_direction}
                        </p>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </section>
    );
  }

  // =========================================================================
  // VIEW B: Deterministic Layer 1-4 Fixes + 3-Seat Council Launch Card
  // =========================================================================
  return (
    <section className="fix-queue-panel" aria-label="Pre-Publish Fixes & AI Council">
      <div className="fix-queue-header">
        <h2 className="fix-queue-title">What to Fix Before You Post</h2>

        <div className="filter-tabs" role="tablist">
          {(
            [
              ["all", `All (${counts.all})`],
              ["must_fix", `Fix First (${counts.must_fix})`],
              ["polish", `Polish (${counts.polish})`],
            ] as [FilterKey, string][]
          ).map(([k, label]) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={filter === k}
              className={`filter-tab ${filter === k ? "active" : ""}`}
              onClick={() => setFilter(k)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="fix-queue-scroll">
        <div className="council-promo-card">
          <div className="council-promo-top">
            <div>
              <strong style={{ fontSize: "13px", color: "var(--ink-primary)", display: "block" }}>
                3-Seat Pre-Publish Review Council
              </strong>
              <span style={{ fontSize: "12px", color: "var(--ink-secondary)" }}>
                Cross-examines your 480p video + audio against all Layer 1–4 measurements:
                Algorithm Simulator · Broadcast Engineer · 11 PM Doomscroller
              </span>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-compact"
              disabled={!canRunCouncil || isCouncilRunning}
              onClick={onRunCouncil}
            >
              {isCouncilRunning ? (
                <Loader2 size={12} className="spin-icon" />
              ) : (
                <Sparkles size={12} />
              )}
              {isCouncilRunning ? "Running..." : "Convene"}
            </button>
          </div>
          {isCouncilRunning && councilProgressMsg && (
            <div className="council-progress-line">
              <Loader2 size={12} className="spin-icon" />
              <span>{councilProgressMsg}</span>
            </div>
          )}
        </div>

        {filtered.length === 0 ? (
          <div className="council-empty-pass">
            <CheckCircle2 size={22} />
            <strong style={{ fontSize: "14px" }}>Everything looks ready to post!</strong>
            <span style={{ fontSize: "12.5px" }}>
              No deterministic issues found in this view — convene the AI Council for deeper creative review.
            </span>
          </div>
        ) : (
          filtered.map(({ ev, key }) => {
            const isSelected = selectedKey === key;
            const badge = impactBadge(ev.severity);
            return (
              <article
                key={key}
                className={`fix-card ${isSelected ? "selected" : ""}`}
                onClick={() => onSelectDiagnostic(ev, key)}
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectDiagnostic(ev, key);
                  }
                }}
              >
                <div className="fix-card-top">
                  <div className="fix-card-badges">
                    <span className={`impact-badge ${badge.cls}`}>{badge.label}</span>
                    <span className="tc-pill">
                      {formatShortRange(ev.start_sec, ev.end_sec)}
                    </span>
                  </div>
                  <span
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "4px",
                      fontSize: "11.5px",
                      color: isSelected
                        ? "var(--accent-terracotta-active)"
                        : "var(--ink-tertiary)",
                      fontWeight: 500,
                    }}
                  >
                    <Crosshair size={12} />
                    Jump to frame
                  </span>
                </div>

                <h3 className="fix-card-heading">{ev.title}</h3>
                <p className="fix-card-detail">{ev.detail}</p>

                <div className="capcut-recipe-box">
                  <div>
                    <span className="capcut-recipe-label">How to Fix in CapCut</span>
                    <p className="capcut-recipe-text">{ev.capcut_action_recipe}</p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-compact"
                    onClick={(e) => handleCopy(e, ev.capcut_action_recipe, key)}
                    title="Copy CapCut fix instructions"
                  >
                    {copiedKey === key ? <Check size={12} /> : <Copy size={12} />}
                    {copiedKey === key ? "Copied" : "Copy"}
                  </button>
                </div>
              </article>
            );
          })
        )}
      </div>
    </section>
  );
};
