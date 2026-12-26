import React, { useState } from "react";
import { ExternalLink, Eye, EyeOff, KeyRound, Sparkles } from "lucide-react";
import type { CouncilModel, CouncilThinkingLevel } from "../types/flight";

export const GEMINI_API_KEY_STORAGE = "pulsescope_gemini_api_key";
export const GEMINI_MODEL_STORAGE = "pulsescope_gemini_model";
export const GEMINI_THINKING_STORAGE = "pulsescope_gemini_thinking";

interface ApiKeyPanelProps {
  apiKey: string;
  model: CouncilModel;
  thinkingLevel: CouncilThinkingLevel;
  onChangeApiKey: (key: string) => void;
  onChangeModel: (model: CouncilModel) => void;
  onChangeThinkingLevel: (level: CouncilThinkingLevel) => void;
}

export const ApiKeyPanel: React.FC<ApiKeyPanelProps> = ({
  apiKey,
  model,
  thinkingLevel,
  onChangeApiKey,
  onChangeModel,
  onChangeThinkingLevel,
}) => {
  const [open, setOpen] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const hasKey = apiKey.trim().length > 0;

  return (
    <div className="watch-popover-anchor">
      <button
        type="button"
        className="btn btn-icon-compact"
        onClick={() => setOpen((prev) => !prev)}
        title={hasKey ? "Gemini BYOK Key Configured" : "Add Gemini API Key"}
        aria-label="Gemini API Key Settings"
      >
        <span className={`watch-dot ${hasKey ? "active" : ""}`} />
        <KeyRound size={13} strokeWidth={1.8} />
        <span className="hide-compact">Key</span>
      </button>

      {open && (
        <div
          className="watch-popover byok-popover"
          role="dialog"
          aria-label="Gemini BYOK Council Settings"
        >
          <div className="byok-popover-head">
            <h4>AI Council Key (BYOK)</h4>
            <Sparkles size={14} style={{ color: "var(--accent-terracotta)", flexShrink: 0 }} />
          </div>
          <p>
            Stored strictly in browser <code>localStorage</code> and sent per-request via{" "}
            <code>X-Gemini-Api-Key</code> (never written to disk).
          </p>

          <label className="byok-field-label" htmlFor="byok-api-key-input">
            Gemini API Key
          </label>
          <div className="byok-input-row">
            <input
              id="byok-api-key-input"
              type={showKey ? "text" : "password"}
              className="text-input"
              placeholder="AIza..."
              value={apiKey}
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => {
                const next = e.target.value;
                onChangeApiKey(next);
                try {
                  if (next.trim()) {
                    localStorage.setItem(GEMINI_API_KEY_STORAGE, next.trim());
                  } else {
                    localStorage.removeItem(GEMINI_API_KEY_STORAGE);
                  }
                } catch {
                  // Ignore storage quota errors
                }
              }}
            />
            <button
              type="button"
              className="btn btn-compact"
              onClick={() => setShowKey((s) => !s)}
              aria-label={showKey ? "Hide API key" : "Show API key"}
              title={showKey ? "Hide API key" : "Show API key"}
            >
              {showKey ? <EyeOff size={13} /> : <Eye size={13} />}
            </button>
          </div>

          <label
            className="byok-field-label"
            htmlFor="byok-model-select"
            style={{ marginTop: "10px" }}
          >
            Council Model
          </label>
          <select
            id="byok-model-select"
            className="text-input byok-select"
            value={model}
            onChange={(e) => {
              const next = e.target.value as CouncilModel;
              onChangeModel(next);
              try {
                localStorage.setItem(GEMINI_MODEL_STORAGE, next);
              } catch {
                // Ignore
              }
            }}
          >
            <option value="gemini-4-hydrogen">
              Gemini 4 Hydrogen (Best Free · Recommended)
            </option>
            <option value="gemini-3.8-flash">Gemini 3.8 Flash (Fallback)</option>
            <option value="gemini-3.5-flash-lite">Gemini 3.5 Flash-Lite (Fastest)</option>
          </select>

          <label
            className="byok-field-label"
            htmlFor="byok-thinking-select"
            style={{ marginTop: "10px" }}
          >
            Thinking Depth
          </label>
          <select
            id="byok-thinking-select"
            className="text-input byok-select"
            value={thinkingLevel}
            onChange={(e) => {
              const next = e.target.value as CouncilThinkingLevel;
              onChangeThinkingLevel(next);
              try {
                localStorage.setItem(GEMINI_THINKING_STORAGE, next);
              } catch {
                // Ignore
              }
            }}
          >
            <option value="HIGH">HIGH — Deep 3-Seat Forensic Audit</option>
            <option value="MEDIUM">MEDIUM — Faster Review</option>
          </select>

          <div className="byok-popover-footer">
            <a
              href="https://aistudio.google.com/apikey"
              target="_blank"
              rel="noopener noreferrer"
              className="byok-link"
            >
              Get a free key
              <ExternalLink size={11} />
            </a>

            <div style={{ display: "flex", gap: "6px" }}>
              {hasKey && (
                <button
                  type="button"
                  className="btn btn-compact"
                  onClick={() => {
                    onChangeApiKey("");
                    try {
                      localStorage.removeItem(GEMINI_API_KEY_STORAGE);
                    } catch {
                      // Ignore
                    }
                  }}
                >
                  Clear
                </button>
              )}
              <button
                type="button"
                className="btn btn-primary btn-compact"
                onClick={() => setOpen(false)}
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
