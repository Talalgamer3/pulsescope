import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  FileSearch,
  Frame,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  Smartphone,
} from "lucide-react";
import type {
  ASRReport,
  OCRFrameObservation,
  PlatformPreset,
} from "../types/flight";
import { formatShortSec } from "../utils/timecode";
import { SafeZoneOverlay } from "./SafeZoneOverlay";

interface VideoStageProps {
  mediaUrl: string;
  fps: number;
  durationSec: number;
  preset: PlatformPreset;
  showChrome: boolean;
  ocrTimeline: OCRFrameObservation[];
  asr: ASRReport;
  videoRef: React.RefObject<HTMLVideoElement>;
  onToggleChrome: () => void;
  onSeekToSecond: (sec: number) => void;
  onSelectPreset?: (preset: PlatformPreset) => void;
}

const PRESET_LABELS: [PlatformPreset, string][] = [
  ["tiktok", "TikTok"],
  ["reels", "IG Reels"],
  ["shorts", "YT Shorts"],
  ["universal_capcut", "Safe Box"],
];

export const VideoStage: React.FC<VideoStageProps> = ({
  mediaUrl,
  fps,
  durationSec,
  preset,
  showChrome,
  ocrTimeline,
  asr,
  videoRef,
  onToggleChrome,
  onSeekToSecond,
  onSelectPreset,
}) => {
  const [isPlaying, setIsPlaying] = useState(false);
  const [quantizedTime, setQuantizedTime] = useState(0);
  const [showProofDrawer, setShowProofDrawer] = useState(false);
  const [showSafeGuide, setShowSafeGuide] = useState(true);
  const [isExpanded, setIsExpanded] = useState(false);
  const [codecError, setCodecError] = useState(false);
  const tcSpanRef = useRef<HTMLSpanElement | null>(null);

  useEffect(() => {
    setCodecError(false);
  }, [mediaUrl]);

  useEffect(() => {
    if (!isExpanded) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsExpanded(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isExpanded]);

  useEffect(() => {
    const vid = videoRef.current;
    if (!vid) return;

    let rafId = 0;
    let lastQuant = -1;

    const syncFrame = () => {
      const t = vid.currentTime || 0;
      if (tcSpanRef.current) {
        tcSpanRef.current.textContent = formatShortSec(t);
      }
      const q = Math.round(t * 4) / 4;
      if (q !== lastQuant) {
        lastQuant = q;
        setQuantizedTime(q);
      }
      if (!vid.paused && !vid.ended) {
        rafId = requestAnimationFrame(syncFrame);
      }
    };

    const onPlay = () => {
      setIsPlaying(true);
      rafId = requestAnimationFrame(syncFrame);
    };
    const onPause = () => {
      setIsPlaying(false);
      cancelAnimationFrame(rafId);
      syncFrame();
    };
    const onTimeOrSeek = () => {
      syncFrame();
    };

    vid.addEventListener("play", onPlay);
    vid.addEventListener("pause", onPause);
    vid.addEventListener("ended", onPause);
    vid.addEventListener("seeked", onTimeOrSeek);
    vid.addEventListener("loadedmetadata", onTimeOrSeek);

    syncFrame();
    return () => {
      cancelAnimationFrame(rafId);
      vid.removeEventListener("play", onPlay);
      vid.removeEventListener("pause", onPause);
      vid.removeEventListener("ended", onPause);
      vid.removeEventListener("seeked", onTimeOrSeek);
      vid.removeEventListener("loadedmetadata", onTimeOrSeek);
    };
  }, [videoRef, fps, mediaUrl]);

  // Deduplicated captions for the "What PulseScope Heard & Read" proof drawer
  const uniqueCaptions = useMemo(() => {
    const seen = new Set<string>();
    const out: { time_sec: number; text: string }[] = [];
    for (const obs of ocrTimeline) {
      if (obs.text === "[VISUAL_TEXT]") continue;
      const key = obs.text.trim().toLowerCase();
      if (key && !seen.has(key)) {
        seen.add(key);
        out.push({ time_sec: obs.time_sec, text: obs.text.trim() });
      }
    }
    return out;
  }, [ocrTimeline]);

  const togglePlay = () => {
    const vid = videoRef.current;
    if (!vid || codecError) return;
    if (vid.paused || vid.ended) {
      void vid.play();
    } else {
      vid.pause();
    }
  };

  const stepFrame = (deltaFrames: number) => {
    const vid = videoRef.current;
    if (!vid) return;
    vid.pause();
    const dt = deltaFrames / Math.max(1, fps);
    const maxT = Number.isFinite(vid.duration) && vid.duration > 0 ? vid.duration : durationSec;
    vid.currentTime = Math.max(0, Math.min(maxT, (vid.currentTime || 0) + dt));
  };

  const progressFrac = durationSec > 0 ? Math.max(0, Math.min(1, quantizedTime / durationSec)) : 0;

  return (
    <>
      {isExpanded && (
        <div
          className="video-expand-backdrop"
          onClick={() => setIsExpanded(false)}
          aria-hidden="true"
        />
      )}

      <section
        className={`video-stage ${isExpanded ? "video-stage-expanded" : ""}`}
        aria-label="9:16 Video Preview & Platform UI Overlay"
      >
        {isExpanded && (
          <div className="video-expanded-header">
            <div className="video-expanded-title">
              <Smartphone size={14} style={{ color: "var(--accent-terracotta)" }} />
              <strong>Live Phone Mockup Preview</strong>
            </div>

            {onSelectPreset && (
              <div className="video-expanded-presets" role="group" aria-label="Mockup App UI">
                {PRESET_LABELS.map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    className={`btn btn-on-dark btn-compact ${preset === id ? "active-toggle" : ""}`}
                    onClick={() => onSelectPreset(id)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}

            <button
              type="button"
              className="btn btn-on-dark btn-compact"
              onClick={() => setIsExpanded(false)}
              title="Close Expanded Preview (Esc)"
            >
              <Minimize2 size={12} />
              Close
            </button>
          </div>
        )}

        <div className="video-bezel-wrap">
          <div className={`video-bezel ${isExpanded ? "video-bezel-iphone" : ""}`}>
            <video
              ref={videoRef}
              className="video-element"
              src={mediaUrl}
              preload="metadata"
              playsInline
              onClick={togglePlay}
              onError={() => setCodecError(true)}
            />
            {codecError && (
              <div className="video-codec-fallback">
                <AlertCircle size={24} style={{ color: "var(--accent-terracotta)" }} />
                <strong style={{ fontSize: "13px" }}>
                  Browser can&apos;t preview this video codec
                </strong>
                <span style={{ fontSize: "11.5px", color: "var(--on-dark-soft)" }}>
                  PulseScope finished analyzing it cleanly, but HEVC / H.265 `.mov` files require
                  exporting as standard H.264 `.mp4` in CapCut for live browser playback.
                </span>
              </div>
            )}
            <SafeZoneOverlay
              preset={preset}
              showChrome={showChrome}
              showSafeGuide={showSafeGuide}
              ocrTimeline={ocrTimeline}
              quantizedTimeSec={quantizedTime}
              progressFrac={progressFrac}
            />

            {!isExpanded && (
              <button
                type="button"
                className="video-quick-expand-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  setIsExpanded(true);
                }}
                title="Expand Full-Size Phone Mockup Preview"
                aria-label="Expand Full-Size Phone Mockup Preview"
              >
                <Maximize2 size={12} />
                Expand
              </button>
            )}
          </div>
        </div>

        {isExpanded && (
          <div className="video-expanded-scrubber">
            <input
              type="range"
              min={0}
              max={durationSec}
              step={0.05}
              value={quantizedTime}
              onChange={(e) => onSeekToSecond(Number(e.target.value))}
              aria-label="Scrub video timeline"
            />
          </div>
        )}

        <div className="transport-bar">
          <div className="transport-group">
            <button
              type="button"
              className="btn btn-on-dark btn-compact"
              onClick={togglePlay}
              title="Play / Pause (Space)"
              aria-label={isPlaying ? "Pause video" : "Play video"}
            >
              {isPlaying ? <Pause size={12} /> : <Play size={12} />}
            </button>

            <button
              type="button"
              className="btn btn-on-dark btn-compact"
              onClick={() => stepFrame(-1)}
              title="Previous frame ([ or Left Arrow)"
              aria-label="Step back 1 frame"
            >
              <ChevronLeft size={12} />
              1f
            </button>

            <span ref={tcSpanRef} className="tc-readout" title="Playhead Time (seconds)">
              0:00.0
            </span>

            <button
              type="button"
              className="btn btn-on-dark btn-compact"
              onClick={() => stepFrame(1)}
              title="Next frame (] or Right Arrow)"
              aria-label="Step forward 1 frame"
            >
              1f
              <ChevronRight size={12} />
            </button>
          </div>

          <div className="transport-group">
            <button
              type="button"
              className={`btn btn-on-dark btn-compact ${showProofDrawer ? "active-toggle" : ""}`}
              onClick={() => setShowProofDrawer((v) => !v)}
              title="See the exact spoken words and on-screen captions PulseScope detected"
            >
              <FileSearch size={12} />
              Proof
            </button>

            <button
              type="button"
              className={`btn btn-on-dark btn-compact ${showChrome ? "active-toggle" : ""}`}
              onClick={onToggleChrome}
              title="Toggle Real TikTok / Reels / Shorts App UI Overlay"
            >
              {showChrome ? <Eye size={12} /> : <EyeOff size={12} />}
              App UI
            </button>

            {showChrome && preset !== "universal_capcut" && (
              <button
                type="button"
                className={`btn btn-on-dark btn-compact ${showSafeGuide ? "active-toggle" : ""}`}
                onClick={() => setShowSafeGuide((v) => !v)}
                title="Toggle Safe-Zone Dashed Box Guide"
              >
                <Frame size={12} />
                Guide
              </button>
            )}

            <button
              type="button"
              className={`btn btn-on-dark btn-compact ${isExpanded ? "active-toggle" : ""}`}
              onClick={() => setIsExpanded((v) => !v)}
              title={isExpanded ? "Dock Preview (Esc)" : "Expand Large Phone Mockup"}
              aria-label={isExpanded ? "Collapse preview" : "Expand preview"}
            >
              {isExpanded ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
            </button>
          </div>
        </div>

        {showProofDrawer && (
          <div className="proof-drawer" aria-label="What PulseScope Heard and Read">
            <p className="proof-section-title">What PulseScope Heard</p>
            {asr.is_speech_driven && asr.words.length > 0 ? (
              <div className="proof-chips">
                {asr.words.slice(0, 60).map((wt, idx) => (
                  <button
                    key={`${wt.start_sec}-${idx}`}
                    type="button"
                    className="proof-chip"
                    onClick={() => onSeekToSecond(wt.start_sec)}
                    title={`Jump to ${formatShortSec(wt.start_sec)}`}
                  >
                    {wt.word}
                  </button>
                ))}
              </div>
            ) : (
              <p style={{ margin: "0 0 8px", color: "var(--on-dark-soft)" }}>
                Music or visual clip (no spoken voice detected).
              </p>
            )}

            <p className="proof-section-title">What PulseScope Read On Screen</p>
            {uniqueCaptions.length > 0 ? (
              <div className="proof-chips" style={{ marginBottom: 0 }}>
                {uniqueCaptions.slice(0, 20).map((cap, idx) => (
                  <button
                    key={`${cap.time_sec}-${idx}`}
                    type="button"
                    className="proof-chip"
                    onClick={() => onSeekToSecond(cap.time_sec)}
                    title={`Jump to ${formatShortSec(cap.time_sec)}`}
                  >
                    {cap.text}
                  </button>
                ))}
              </div>
            ) : (
              <p style={{ margin: 0, color: "var(--on-dark-soft)" }}>
                No burned-in captions detected on screen.
              </p>
            )}
          </div>
        )}
      </section>
    </>
  );
};
