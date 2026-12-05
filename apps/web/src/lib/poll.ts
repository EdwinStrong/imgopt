import { api } from "./api";
import type { JobSession } from "./job-session";
import type { Job } from "./state";

export class JobGoneError extends Error {
  constructor() {
    super("job_gone");
    this.name = "JobGoneError";
  }
}

const DELAYS = [1_000, 1_500, 2_000, 3_000, 5_000] as const;
const MAX_WAIT_MS = 15 * 60 * 1_000;

export async function pollJob(
  session: JobSession,
  onUpdate: (job: Job) => void,
  signal: AbortSignal,
): Promise<Job> {
  const deadline = Date.now() + MAX_WAIT_MS;
  let attempt = 0;

  while (true) {
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    await waitWhileHidden(signal);

    const { data, response } = await api.GET("/api/v1/jobs/{job_id}", {
      params: { path: { job_id: session.jobId } },
      headers: { "X-Imgopt-Job-Token": session.accessToken },
      signal,
    });

    if (response.status === 403 || response.status === 410) {
      throw new JobGoneError();
    }
    if (!data) {
      throw new Error(`poll_failed_${response.status}`);
    }

    onUpdate(data);
    if (data.status === "succeeded" || data.status === "failed") {
      return data;
    }
    if (Date.now() > deadline) {
      throw new Error("poll_timeout");
    }

    const delay = DELAYS[Math.min(attempt, DELAYS.length - 1)] ?? 5_000;
    attempt += 1;
    await sleep(delay + Math.random() * 300, signal);
  }
}

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = window.setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    function onAbort() {
      window.clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    }
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

async function waitWhileHidden(signal: AbortSignal): Promise<void> {
  if (typeof document === "undefined" || !document.hidden) return;

  await new Promise<void>((resolve, reject) => {
    const onVisibility = () => {
      if (document.hidden) return;
      document.removeEventListener("visibilitychange", onVisibility);
      signal.removeEventListener("abort", onAbort);
      resolve();
    };
    const onAbort = () => {
      document.removeEventListener("visibilitychange", onVisibility);
      reject(new DOMException("Aborted", "AbortError"));
    };
    document.addEventListener("visibilitychange", onVisibility);
    signal.addEventListener("abort", onAbort, { once: true });
  });
}
