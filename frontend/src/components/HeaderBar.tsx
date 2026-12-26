import React, { useRef, useState } from "react";
import {
  Check,
  ClipboardCheck,
  Download,
  FolderSync,
  Loader2,
  Share2,
  Sparkles,
  Upload,
} from "lucide-react";
import type {
  CouncilModel,
  CouncilThinkingLevel,
  FlightReportJSON,
  JobSummary,
  PlatformPreset,
} from "../types/flight";
import { SAFEZONE_PRESETS } from "../utils/safezones";
import { formatShortSec } from "../utils/timecode";
import { ApiKeyPanel } from "./ApiKeyPanel";

interface HeaderBarProps {
  jobs: JobSummary[];
  activeJobId: string | null;
  activeReport: FlightReportJSON | null;
  viewPreset: PlatformPreset;
  watchDir: string | null;
  isBusy: boolean;
  geminiApiKey: string;
  geminiModel: CouncilModel;
  geminiThinking: CouncilThinkingLevel;
  isCouncilRunning: boolean;
  onChangeGeminiApiKey: (key: string) => void;
  onChangeGeminiModel: (model: CouncilModel) => void;
  onChangeGeminiThinking: (level: CouncilThinkingLevel) => void;
  onRunAiCouncil: () => void;
  onSelectJob: (jobId: string) => void;
  onUploadFile: (file: File) => void;
  onSelectPlatformPreset: (preset: PlatformPreset) => void;
  onConfigureWatch: (dir: string | null) => Promise<void>;
}

/** Signature Anthropic-inspired warm-ink radial spike mark. */
export const RadialSpikeGlyph: React.FC<{ size?: number; className?: string }> = ({
  size = 18,
  className = "brand-spike-mark",
}) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    className={className}
    aria-hidden="true"
  >
    <g stroke="currentColor" strokeWidth="2.1" strokeLinecap="round">
      <line x1="12" y1="2.2" x2="12" y2="21.8" />
      <line x1="2.2" y1="12" x2="21.8" y2="12" />
      <line x1="5.1" y1="5.1" x2="18.9" y2="18.9" />
      <line x1="18.9" y1="5.1" x2="5.1" y2="18.9" />
      <line x1="8.3" y1="3.0" x2="15.7" y2="21.0" strokeWidth="1.4" />
      <line x1="3.0" y1="15.7" x2="21.0" y2="8.3" strokeWidth="1.4" />
    </g>
  </svg>
);

const PLATFORM_LABELS: Record<PlatformPreset, string> = {
  tiktok: "TikTok",
  reels: "Reels",
  shorts: "Shorts",
  universal_capcut: "CapCut",
};

export const HeaderBar: React.FC<HeaderBarProps> = ({
  jobs,
  activeJobId,
  activeReport,
  viewPreset,
  watchDir,
  isBusy,
  geminiApiKey,
  geminiModel,
  geminiThinking,
  isCouncilRunning,
  onChangeGeminiApiKey,
  onChangeGeminiModel,
  onChangeGeminiThinking,
  onRunAiCouncil,
  onSelectJob,
  onUploadFile,
  onSelectPlatformPreset,
  onConfigureWatch,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [watchOpen, setWatchOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [watchDraft, setWatchDraft] = useState(watchDir ?? "");
  const [watchSaving, setWatchSaving] = useState(false);
  const [copiedChecklist, setCopiedChecklist] = useState(false);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (f) {
      onUploadFile(f);
      e.target.value = "";
    }
  };

  const handleCopyChecklist = async () => {
    if (!activeReport) return;
    const actionable = activeReport.diagnostics.filter((d) => d.severity !== "INFO");
    const lines = [
      `PulseScope CapCut Fix Checklist — ${activeReport.input_meta.filename}`,
      "",
      ...(actionable.length === 0
        ? ["All checks passed — ready to upload."]
        : actionable.map(
            (ev, idx) =>
              `${idx + 1}. [${formatShortSec(ev.start_sec)}] ${ev.title}\n   Fix: ${ev.capcut_action_recipe}`
          )),
    ];
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      setCopiedChecklist(true);
      window.setTimeout(() => setCopiedChecklist(false), 1800);
    } catch {
      // Clipboard restricted
    }
  };

  const handleSaveWatch = async (e: React.FormEvent) => {
    e.preventDefault();
    setWatchSaving(true);
    try {
      await onConfigureWatch(watchDraft.trim() || null);
      setWatchOpen(false);
    } finally {
      setWatchSaving(false);
    }
  };

  const handleClearWatch = async () => {
    setWatchSaving(true);
    try {
      await onConfigureWatch(null);
      setWatchDraft("");
      setWatchOpen(false);
    } finally {
      setWatchSaving(false);
    }
  };

  return (
    <header className="header-bar">
      <div className="header-brand">
        <div className="brand-lockup">
          <RadialSpikeGlyph size={18} />
          <h1 className="header-wordmark">PulseScope</h1>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept=".mp4,.mov,video/mp4,video/quicktime"
          style={{ display: "none" }}
          onChange={handleFileChange}
        />

        <button
          type="button"
          className="btn"
          onClick={() => fileInputRef.current?.click()}
          title="Open a CapCut .mp4 or .mov video"
        >
          <Upload size={13} strokeWidth={1.8} />
          Open Video
        </button>

        {jobs.length > 0 && (
          <select
            className="job-select"
            aria-label="Recent analyzed videos"
            value={activeJobId ?? ""}
            onChange={(e) => {
              if (e.target.value) onSelectJob(e.target.value);
            }}
          >
            {jobs.map((j) => (
              <option key={j.job_id} value={j.job_id}>
                {j.source === "folder_watch" ? "[Auto] " : ""}
                {j.filename}
                {j.status !== "completed" ? ` (${j.status})` : ""}
              </option>
            ))}
          </select>
        )}
      </div>

      <div className="header-controls">
        <div className="preset-segmented" role="group" aria-label="Platform View">
          {(["tiktok", "reels", "shorts", "universal_capcut"] as PlatformPreset[]).map((key) => (
            <button
              key={key}
              type="button"
              disabled={isBusy}
              className={`preset-btn ${viewPreset === key ? "active" : ""}`}
              onClick={() => onSelectPlatformPreset(key)}
              title={`Preview ${SAFEZONE_PRESETS[key].label} button & caption zones`}
            >
              {PLATFORM_LABELS[key]}
            </button>
          ))}
        </div>

        <button
          type="button"
          className="btn btn-primary"
          disabled={
            !activeReport ||
            !activeReport.layer4_psychophysics ||
            geminiApiKey.trim().length === 0 ||
            isCouncilRunning
          }
          onClick={onRunAiCouncil}
          title={
            geminiApiKey.trim().length === 0
              ? "Add your Gemini API key first"
              : !activeReport?.layer4_psychophysics
                ? "Load and analyze a video first"
                : "Convene 3-Seat AI Council (Algorithm + Engineer + Editor)"
          }
        >
          {isCouncilRunning ? (
            <Loader2 size={13} className="spin-icon" />
          ) : (
            <Sparkles size={13} />
          )}
          {isCouncilRunning ? "Convening Council..." : "Run AI Council"}
        </button>

        <div className="watch-popover-anchor">
          <button
            type="button"
            className="btn btn-icon-compact"
            onClick={() => {
              setWatchDraft(watchDir ?? "");
              setWatchOpen((prev) => !prev);
              setExportOpen(false);
            }}
            title={watchDir ? `Watching ${watchDir}` : "Auto-watch CapCut exports folder"}
            aria-label="Watch Folder Settings"
          >
            <span className={`watch-dot ${watchDir ? "active" : ""}`} />
            <FolderSync size={13} strokeWidth={1.8} />
          </button>

          {watchOpen && (
            <div className="watch-popover">
              <h4>Auto-Watch CapCut Exports</h4>
              <p>
                Automatically checks every new <code>.mp4</code> or <code>.mov</code> the moment
                CapCut finishes exporting it.
              </p>
              <form onSubmit={handleSaveWatch}>
                <input
                  type="text"
                  className="text-input"
                  placeholder="C:\Users\...\CapCut Exports"
                  value={watchDraft}
                  onChange={(e) => setWatchDraft(e.target.value)}
                />
                <div
                  style={{
                    display: "flex",
                    justifyContent: "flex-end",
                    gap: "8px",
                    marginTop: "10px",
                  }}
                >
                  {watchDir && (
                    <button
                      type="button"
                      className="btn btn-compact"
                      disabled={watchSaving}
                      onClick={handleClearWatch}
                    >
                      Turn Off
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-ghost btn-compact"
                    onClick={() => setWatchOpen(false)}
                  >
                    Close
                  </button>
                  <button
                    type="submit"
                    className="btn btn-primary btn-compact"
                    disabled={watchSaving}
                  >
                    Save
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>

        <ApiKeyPanel
          apiKey={geminiApiKey}
          model={geminiModel}
          thinkingLevel={geminiThinking}
          onChangeApiKey={onChangeGeminiApiKey}
          onChangeModel={onChangeGeminiModel}
          onChangeThinkingLevel={onChangeGeminiThinking}
        />

        <div className="watch-popover-anchor">
          <button
            type="button"
            className="btn btn-icon-compact"
            disabled={!activeReport}
            onClick={() => {
              setExportOpen((prev) => !prev);
              setWatchOpen(false);
            }}
            title="Export Fix Checklist or CapCut CSV Cue Sheet"
            aria-label="Export Options"
          >
            <Share2 size={13} strokeWidth={1.8} />
          </button>

          {exportOpen && activeReport && (
            <div className="watch-popover export-popover">
              <h4>Export &amp; Cue Sheet</h4>
              <div className="export-popover-actions">
                <button
                  type="button"
                  className="btn"
                  style={{ width: "100%", justifyContent: "flex-start" }}
                  onClick={() => void handleCopyChecklist()}
                >
                  {copiedChecklist ? <Check size={13} /> : <ClipboardCheck size={13} />}
                  {copiedChecklist ? "Checklist Copied!" : "Copy Fix Checklist"}
                </button>
                <a
                  className="btn btn-primary"
                  style={{ width: "100%", justifyContent: "flex-start" }}
                  href={activeJobId ? `/api/jobs/${encodeURIComponent(activeJobId)}/export/csv` : undefined}
                  download
                  onClick={() => setExportOpen(false)}
                >
                  <Download size={13} strokeWidth={1.8} />
                  Download Cue Sheet (.csv)
                </a>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
