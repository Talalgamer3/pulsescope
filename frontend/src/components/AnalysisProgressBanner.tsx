import React from "react";
import { Loader2 } from "lucide-react";
import type { ProgressBannerState } from "../types/flight";

interface AnalysisProgressBannerProps {
  progress: ProgressBannerState | null;
  watchNotice: string | null;
}

export const AnalysisProgressBanner: React.FC<AnalysisProgressBannerProps> = ({
  progress,
  watchNotice,
}) => {
  if (!progress && !watchNotice) return null;

  return (
    <div className="progress-banner" role="status" aria-live="polite">
      {progress ? (
        <>
          <Loader2
            size={15}
            strokeWidth={2}
            style={{ color: "var(--accent-terracotta)", flexShrink: 0 }}
          />
          <span style={{ fontWeight: 600, fontSize: "12.5px" }}>
            {progress.filename}
          </span>
          <span style={{ color: "var(--ink-secondary)", fontSize: "12px" }}>
            {progress.message}
          </span>
          <div className="progress-track">
            <div
              className="progress-fill"
              style={{ width: `${Math.max(4, Math.min(100, progress.progress_pct))}%` }}
            />
          </div>
          <span className="mono-tc" style={{ fontSize: "11.5px", color: "var(--ink-secondary)" }}>
            {progress.progress_pct}%
          </span>
        </>
      ) : (
        <span style={{ fontSize: "12px", color: "var(--status-pass)", fontWeight: 500 }}>
          {watchNotice}
        </span>
      )}
    </div>
  );
};
