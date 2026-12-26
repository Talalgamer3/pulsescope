import React, { useCallback, useEffect, useRef, useState } from "react";
import { FolderSync, Sparkles, Upload, X } from "lucide-react";
import {
  analyzeSampleVideo,
  configureWatchDir,
  fetchHealth,
  fetchJobDetail,
  fetchJobs,
  represetJob,
  uploadVideoForAnalysis,
} from "./api/client";
import {
  GEMINI_API_KEY_STORAGE,
  GEMINI_MODEL_STORAGE,
  GEMINI_THINKING_STORAGE,
} from "./components/ApiKeyPanel";
import { AnalysisProgressBanner } from "./components/AnalysisProgressBanner";
import { ClearanceStrip } from "./components/ClearanceStrip";
import { CockpitTelemetryStrip } from "./components/CockpitTelemetryStrip";
import { type CouncilTab, FixQueue } from "./components/FixQueue";
import { HeaderBar, RadialSpikeGlyph } from "./components/HeaderBar";
import { RetentionTerrain3D } from "./components/RetentionTerrain3D";
import { VideoStage } from "./components/VideoStage";
import { runAiCouncil } from "./api/client";
import type {
  CouncilAuditResult,
  CouncilModel,
  CouncilPlatform,
  CouncilThinkingLevel,
  CutOrder,
  DiagnosticEvent,
  JobDetail,
  JobSummary,
  PlatformPreset,
  ProgressBannerState,
} from "./types/flight";

export const App: React.FC = () => {
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [activeJob, setActiveJob] = useState<JobDetail | null>(null);
  const [viewPreset, setViewPreset] = useState<PlatformPreset>("tiktok");
  const [watchDir, setWatchDir] = useState<string | null>(null);
  const [watchInput, setWatchInput] = useState("");
  const [showChrome, setShowChrome] = useState(true);
  const [progress, setProgress] = useState<ProgressBannerState | null>(null);
  const [watchNotice, setWatchNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [selectedDiag, setSelectedDiag] = useState<{
    ev: DiagnosticEvent;
    key: string;
  } | null>(null);

  const [geminiApiKey, setGeminiApiKey] = useState<string>(() => {
    try {
      return localStorage.getItem(GEMINI_API_KEY_STORAGE) ?? "";
    } catch {
      return "";
    }
  });
  const [geminiModel, setGeminiModel] = useState<CouncilModel>(() => {
    try {
      const saved = localStorage.getItem(GEMINI_MODEL_STORAGE);
      if (saved === "gemini-3.8-flash" || saved === "gemini-3.5-flash-lite") {
        return saved;
      }
      return "gemini-4-hydrogen";
    } catch {
      return "gemini-4-hydrogen";
    }
  });
  const [geminiThinking, setGeminiThinking] = useState<CouncilThinkingLevel>(() => {
    try {
      return localStorage.getItem(GEMINI_THINKING_STORAGE) === "MEDIUM" ? "MEDIUM" : "HIGH";
    } catch {
      return "HIGH";
    }
  });
  const [councilStatus, setCouncilStatus] = useState<string | null>(null);
  const [isCouncilRunning, setIsCouncilRunning] = useState(false);
  const [councilByJob, setCouncilByJob] = useState<Record<string, CouncilAuditResult>>({});
  const [councilTab, setCouncilTab] = useState<CouncilTab>("cut_orders");
  const [selectedCutOrderId, setSelectedCutOrderId] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement>(null);
  const emptyFileInputRef = useRef<HTMLInputElement | null>(null);
  const dragDepthRef = useRef(0);

  const loadJob = useCallback(async (jobId: string) => {
    try {
      const detail = await fetchJobDetail(jobId);
      setActiveJob(detail);
      setSelectedDiag(null);
      setSelectedCutOrderId(null);
      if (detail.ai_council) {
        setCouncilByJob((prev) => ({
          ...prev,
          [detail.job_id]: detail.ai_council!,
        }));
      }
      if (detail.report) {
        setViewPreset(detail.report.input_meta.platform_preset);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not load video report");
    }
  }, []);

  const refreshJobList = useCallback(async () => {
    try {
      const list = await fetchJobs();
      setJobs(list);
      return list;
    } catch {
      return [];
    }
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const [health, list] = await Promise.all([fetchHealth(), fetchJobs()]);
        setWatchDir(health.watch_dir);
        setWatchInput(health.watch_dir ?? "");
        setJobs(list);
        const firstDone = list.find((j) => j.status === "completed");
        if (firstDone) {
          await loadJob(firstDone.job_id);
        }
      } catch (err) {
        setErrorMsg(
          err instanceof Error
            ? `Could not connect to local PulseScope server: ${err.message}`
            : "Could not connect to local PulseScope server"
        );
      }
    })();
  }, [loadJob]);

  useEffect(() => {
    const es = new EventSource("/api/events");

    es.addEventListener("job_queued", (e) => {
      const data = JSON.parse((e as MessageEvent).data) as JobSummary;
      setProgress({
        job_id: data.job_id,
        filename: data.filename,
        stage: "queued",
        progress_pct: 4,
        message: "Starting offline check...",
      });
      void refreshJobList();
    });

    es.addEventListener("job_progress", (e) => {
      const data = JSON.parse((e as MessageEvent).data) as ProgressBannerState;
      setProgress(data);
    });

    es.addEventListener("job_completed", (e) => {
      const data = JSON.parse((e as MessageEvent).data) as JobSummary;
      setProgress(null);
      void refreshJobList();
      void loadJob(data.job_id);
    });

    es.addEventListener("job_failed", (e) => {
      const data = JSON.parse((e as MessageEvent).data) as {
        filename: string;
        error: string;
      };
      setProgress(null);
      setErrorMsg(`Could not check ${data.filename}: ${data.error}`);
      void refreshJobList();
    });

    es.addEventListener("watch_detected", (e) => {
      const data = JSON.parse((e as MessageEvent).data) as { filename: string };
      setWatchNotice(`Detected new CapCut export: ${data.filename}`);
      window.setTimeout(() => setWatchNotice(null), 5000);
    });

    es.addEventListener("ai_council_progress", (e) => {
      const data = JSON.parse((e as MessageEvent).data) as { job_id: string; message: string };
      setCouncilStatus(data.message);
    });

    return () => {
      es.close();
    };
  }, [loadJob, refreshJobList]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const vid = videoRef.current;
      if (!vid || !activeJob?.report) return;

      const fps = Math.max(1, activeJob.report.input_meta.fps || 30);
      if (e.code === "Space") {
        e.preventDefault();
        if (vid.paused || vid.ended) {
          void vid.play();
        } else {
          vid.pause();
        }
      } else if (e.key === "[" || e.key === "ArrowLeft") {
        e.preventDefault();
        vid.pause();
        vid.currentTime = Math.max(0, (vid.currentTime || 0) - 1 / fps);
      } else if (e.key === "]" || e.key === "ArrowRight") {
        e.preventDefault();
        vid.pause();
        const maxT =
          Number.isFinite(vid.duration) && vid.duration > 0
            ? vid.duration
            : activeJob.report.input_meta.duration_sec;
        vid.currentTime = Math.min(maxT, (vid.currentTime || 0) + 1 / fps);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeJob]);

  const handleUploadFile = async (file: File) => {
    setErrorMsg(null);
    try {
      const res = await uploadVideoForAnalysis(file, viewPreset);
      setProgress({
        job_id: res.job_id,
        filename: res.filename,
        stage: "queued",
        progress_pct: 5,
        message: "Loading video locally...",
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Upload failed");
    }
  };

  const handleTrySample = async () => {
    setErrorMsg(null);
    try {
      const res = await analyzeSampleVideo(viewPreset);
      setProgress({
        job_id: res.job_id,
        filename: res.filename,
        stage: "queued",
        progress_pct: 5,
        message: "Analyzing sample CapCut clip...",
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Sample video unavailable");
    }
  };

  // Instant <15ms server-side safe-zone update when switching TikTok/Reels/Shorts/CapCut Safe!
  const handleSelectPlatformPreset = async (preset: PlatformPreset) => {
    setViewPreset(preset);
    if (!activeJob || !activeJob.report || activeJob.report.input_meta.platform_preset === preset) {
      return;
    }
    try {
      const res = await represetJob(activeJob.job_id, preset);
      await loadJob(res.job_id);
      void refreshJobList();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not switch platform view");
    }
  };

  const handleConfigureWatch = async (dir: string | null) => {
    setErrorMsg(null);
    try {
      const res = await configureWatchDir(dir, viewPreset);
      setWatchDir(res.watch_dir);
      setWatchInput(res.watch_dir ?? "");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Folder not found");
      throw err;
    }
  };

  const handleSeekToSecond = (sec: number) => {
    const vid = videoRef.current;
    if (vid) {
      vid.pause();
      vid.currentTime = Math.max(0, sec);
    }
  };

  const handleSelectDiagnostic = (ev: DiagnosticEvent, key: string) => {
    setSelectedDiag({ ev, key });
    setSelectedCutOrderId(null);
    handleSeekToSecond(ev.start_sec);
    if (ev.code === "SAFEZONE_CAPTION_OCCLUSION" || ev.code === "FACE_SAFEZONE_CLIP") {
      setShowChrome(true);
    }
  };

  const handleSelectCutOrder = (order: CutOrder) => {
    setSelectedCutOrderId(order.id);
    setSelectedDiag(null);
    setCouncilTab("cut_orders");
    handleSeekToSecond(order.start_sec);
    if (order.target_layer === "caption") {
      setShowChrome(true);
    }
  };

  const handleSeekToThought = (sec: number) => {
    setCouncilTab("viewer");
    handleSeekToSecond(sec);
  };

  const handleRunAiCouncil = async () => {
    if (!activeJob || !activeJob.report || !activeJob.report.layer4_psychophysics) {
      return;
    }
    if (!geminiApiKey.trim()) {
      setErrorMsg("Please add your Gemini API key first.");
      return;
    }

    setErrorMsg(null);
    setIsCouncilRunning(true);
    setCouncilStatus("Encoding 480p proxy...");

    try {
      const councilPlatform: CouncilPlatform =
        viewPreset === "universal_capcut" ? "capcut" : viewPreset;
      const result = await runAiCouncil(activeJob.job_id, geminiApiKey, {
        model: geminiModel,
        platform: councilPlatform,
        thinking_level: geminiThinking,
      });

      setCouncilByJob((prev) => ({
        ...prev,
        [activeJob.job_id]: result,
      }));
      setCouncilTab("cut_orders");
      if (result.cut_orders.length > 0) {
        setSelectedCutOrderId(result.cut_orders[0].id);
      }
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "AI Council failed due to an unexpected error.";
      setErrorMsg(`AI Council: ${msg}`);
    } finally {
      setIsCouncilRunning(false);
      setCouncilStatus(null);
    }
  };

  const handleDragEnter = (e: React.DragEvent) => {
    e.preventDefault();
    dragDepthRef.current += 1;
    if (e.dataTransfer.types.includes("Files")) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) {
      setIsDragging(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    dragDepthRef.current = 0;
    setIsDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) {
      void handleUploadFile(f);
    }
  };

  const report = activeJob?.report ?? null;
  const activeCouncil = activeJob
    ? (councilByJob[activeJob.job_id] ?? activeJob.ai_council ?? null)
    : null;
  const criticalThoughts = activeCouncil
    ? activeCouncil.viewer_seat.doomscroller_monologue.filter((m) => m.swipe_risk === "CRITICAL")
    : [];

  return (
    <div
      className="studio-shell"
      onDragEnter={handleDragEnter}
      onDragOver={(e) => e.preventDefault()}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <HeaderBar
        jobs={jobs}
        activeJobId={activeJob?.job_id ?? null}
        activeReport={report}
        viewPreset={viewPreset}
        watchDir={watchDir}
        isBusy={progress !== null}
        geminiApiKey={geminiApiKey}
        geminiModel={geminiModel}
        geminiThinking={geminiThinking}
        isCouncilRunning={isCouncilRunning}
        onChangeGeminiApiKey={setGeminiApiKey}
        onChangeGeminiModel={setGeminiModel}
        onChangeGeminiThinking={setGeminiThinking}
        onRunAiCouncil={() => void handleRunAiCouncil()}
        onSelectJob={(id) => void loadJob(id)}
        onUploadFile={(f) => void handleUploadFile(f)}
        onSelectPlatformPreset={(p) => void handleSelectPlatformPreset(p)}
        onConfigureWatch={handleConfigureWatch}
      />

      <AnalysisProgressBanner progress={progress} watchNotice={watchNotice} />

      {councilStatus && (
        <div className="ai-status-banner" role="status">
          <Sparkles size={13} style={{ color: "var(--accent-terracotta)", flexShrink: 0 }} />
          <span>{councilStatus}</span>
        </div>
      )}

      {report && activeJob ? (
        <>
          <ClearanceStrip
            report={report}
            aiCouncil={activeCouncil}
            onJumpToCliff={handleSeekToSecond}
          />

          <main className="main-workspace">
            <div className="stage-column">
              <VideoStage
                mediaUrl={activeJob.media_url}
                fps={report.input_meta.fps}
                durationSec={report.input_meta.duration_sec}
                preset={viewPreset}
                showChrome={showChrome}
                ocrTimeline={report.layer1_hygiene.ocr_timeline}
                asr={report.layer3_cognitive.asr}
                videoRef={videoRef}
                onToggleChrome={() => setShowChrome((v) => !v)}
                onSeekToSecond={handleSeekToSecond}
                onSelectPreset={(p) => void handleSelectPlatformPreset(p)}
              />
              <CockpitTelemetryStrip report={report} />
            </div>

            <FixQueue
              report={report}
              selectedKey={selectedDiag?.key ?? null}
              onSelectDiagnostic={handleSelectDiagnostic}
              aiCouncil={activeCouncil}
              isCouncilRunning={isCouncilRunning}
              councilProgressMsg={councilStatus}
              activeTab={councilTab}
              onChangeTab={setCouncilTab}
              selectedCutOrderId={selectedCutOrderId}
              onSelectCutOrder={handleSelectCutOrder}
              onSeekToSecond={handleSeekToSecond}
              canRunCouncil={
                Boolean(report.layer4_psychophysics) && geminiApiKey.trim().length > 0
              }
              onRunCouncil={() => void handleRunAiCouncil()}
            />
          </main>

          <RetentionTerrain3D
            report={report}
            selectedDiagnostic={selectedDiag?.ev ?? null}
            videoRef={videoRef}
            cutOrders={activeCouncil?.cut_orders}
            selectedCutOrderId={selectedCutOrderId}
            onSelectCutOrder={handleSelectCutOrder}
            criticalThoughts={criticalThoughts}
            onSeekToThought={handleSeekToThought}
          />
        </>
      ) : (
        <main className="empty-studio">
          <div className="empty-grid">
            <div className="empty-card">
              <RadialSpikeGlyph size={28} />
              <h2>Check your edit before TikTok does.</h2>
              <p>
                Drop any CapCut export (<code>.mp4</code> or <code>.mov</code>) to catch hidden
                subtitles, quiet audio, and the exact second viewers are likely to swipe away —
                100% offline on your computer.
              </p>

              <input
                ref={emptyFileInputRef}
                type="file"
                accept=".mp4,.mov,video/mp4,video/quicktime"
                style={{ display: "none" }}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) {
                    void handleUploadFile(f);
                    e.target.value = "";
                  }
                }}
              />

              <div className="empty-drop-area">
                <div className="empty-cta-row">
                  <button
                    type="button"
                    className="btn btn-primary"
                    style={{ height: "38px", padding: "0 18px", fontSize: "13.5px" }}
                    onClick={() => emptyFileInputRef.current?.click()}
                  >
                    <Upload size={15} />
                    Open CapCut Export (.mp4 / .mov)
                  </button>

                  <button
                    type="button"
                    className="btn"
                    style={{ height: "38px", padding: "0 16px", fontSize: "13.5px" }}
                    disabled={progress !== null}
                    onClick={() => void handleTrySample()}
                  >
                    <Sparkles size={14} style={{ color: "var(--accent-terracotta)" }} />
                    Try Sample Video
                  </button>
                </div>
                <span style={{ fontSize: "12px", color: "var(--ink-tertiary)" }}>
                  or drag &amp; drop your video anywhere into this window
                </span>
              </div>
            </div>

            <div className="watch-onboarding-card">
              <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                <FolderSync size={20} style={{ color: "var(--accent-terracotta)", flexShrink: 0 }} />
                <div>
                  <strong style={{ fontSize: "13.5px", color: "var(--ink-primary)", display: "block" }}>
                    Auto-Watch Your CapCut Exports Folder
                  </strong>
                  <span style={{ fontSize: "12px", color: "var(--ink-secondary)" }}>
                    Every time you export from CapCut, PulseScope opens your fix checklist automatically.
                  </span>
                </div>
              </div>
              <form
                className="watch-onboarding-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleConfigureWatch(watchInput.trim() || null);
                }}
              >
                <input
                  type="text"
                  className="text-input"
                  placeholder="C:\Users\...\CapCut Exports"
                  value={watchInput}
                  onChange={(e) => setWatchInput(e.target.value)}
                />
                <button type="submit" className="btn btn-primary" style={{ height: "34px" }}>
                  {watchDir ? "Update" : "Turn On"}
                </button>
              </form>
            </div>
          </div>
        </main>
      )}

      {isDragging && (
        <div className="drag-overlay">
          <Upload size={34} strokeWidth={1.6} style={{ color: "var(--accent-terracotta)" }} />
          <div className="serif-title" style={{ fontSize: "26px" }}>
            Drop your CapCut export to run a quick check
          </div>
          <span style={{ fontSize: "12.5px", color: "var(--ink-secondary)" }}>
            100% offline · Never uploaded to the cloud
          </span>
        </div>
      )}

      {errorMsg && (
        <div className="error-toast" role="alert">
          <span>{errorMsg}</span>
          <button
            type="button"
            className="btn btn-on-dark btn-compact"
            onClick={() => setErrorMsg(null)}
            aria-label="Dismiss message"
          >
            <X size={13} />
          </button>
        </div>
      )}
    </div>
  );
};
