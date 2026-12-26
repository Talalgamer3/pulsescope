import type {
  CouncilAuditResult,
  CouncilModel,
  CouncilPlatform,
  CouncilThinkingLevel,
  HealthResponse,
  JobDetail,
  JobSummary,
  PlatformPreset,
} from "../types/flight";

async function parseOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") {
        msg = body.detail;
      }
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return parseOrThrow<HealthResponse>(await fetch("/api/health"));
}

export async function fetchJobs(): Promise<JobSummary[]> {
  return parseOrThrow<JobSummary[]>(await fetch("/api/jobs"));
}

export async function fetchJobDetail(jobId: string): Promise<JobDetail> {
  return parseOrThrow<JobDetail>(await fetch(`/api/jobs/${encodeURIComponent(jobId)}`));
}

export async function uploadVideoForAnalysis(
  file: File,
  preset: PlatformPreset
): Promise<{ job_id: string; status: string; filename: string; preset: PlatformPreset }> {
  const form = new FormData();
  form.append("file", file);
  form.append("preset", preset);
  const res = await fetch("/api/analyze/upload", {
    method: "POST",
    body: form,
  });
  return parseOrThrow(res);
}

export async function analyzeLocalPath(
  filePath: string,
  preset: PlatformPreset
): Promise<{ job_id: string; status: string; filename: string; preset: PlatformPreset }> {
  const res = await fetch("/api/analyze/local", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ file_path: filePath, preset }),
  });
  return parseOrThrow(res);
}

export async function analyzeSampleVideo(
  preset: PlatformPreset
): Promise<{ job_id: string; status: string; filename: string; preset: PlatformPreset }> {
  const res = await fetch("/api/analyze/sample", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ preset }),
  });
  return parseOrThrow(res);
}

export async function represetJob(
  jobId: string,
  preset: PlatformPreset
): Promise<{ job_id: string; status: string; filename: string; preset: PlatformPreset }> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/represet`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ preset }),
  });
  return parseOrThrow(res);
}

export async function configureWatchDir(
  watchDir: string | null,
  preset: PlatformPreset
): Promise<{ watch_dir: string | null; preset: PlatformPreset }> {
  const res = await fetch("/api/watch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ watch_dir: watchDir, preset }),
  });
  return parseOrThrow(res);
}

export async function runAiCouncil(
  jobId: string,
  apiKey: string,
  payload: {
    model: CouncilModel;
    platform: CouncilPlatform;
    thinking_level: CouncilThinkingLevel;
  }
): Promise<CouncilAuditResult> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/ai-council`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Gemini-Api-Key": apiKey.trim(),
    },
    body: JSON.stringify(payload),
  });
  return parseOrThrow<CouncilAuditResult>(res);
}
