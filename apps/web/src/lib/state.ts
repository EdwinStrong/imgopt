import type { components } from "./api-types";

export type Job = components["schemas"]["JobSchema"];
export type JobStatus = Job["status"];

export type Phase =
  | "idle"
  | "ready"
  | "requesting_ticket"
  | "uploading"
  | "processing"
  | "succeeded"
  | "failed";

export interface OptimizerState {
  phase: Phase;
  file: File | null;
  previewUrl: string | null;
  uploadProgress: number;
  jobId: string | null;
  job: Job | null;
  error: string | null;
}

export const initialState: OptimizerState = {
  phase: "idle",
  file: null,
  previewUrl: null,
  uploadProgress: 0,
  jobId: null,
  job: null,
  error: null,
};

export type OptimizerAction =
  | { type: "file_selected"; file: File; previewUrl: string }
  | { type: "file_error"; message: string }
  | { type: "ticket_requested" }
  | { type: "ticket_received"; jobId: string }
  | { type: "upload_progress"; percent: number }
  | { type: "upload_complete" }
  | { type: "job_updated"; job: Job }
  | { type: "error"; message: string }
  | { type: "download_error"; message: string }
  | { type: "job_gone"; message: string }
  | { type: "resume"; jobId: string }
  | { type: "reset" };

const BUSY: ReadonlySet<Phase> = new Set([
  "requesting_ticket",
  "uploading",
  "processing",
]);

export function isBusy(state: OptimizerState): boolean {
  return BUSY.has(state.phase);
}

export function reducer(state: OptimizerState, action: OptimizerAction): OptimizerState {
  switch (action.type) {
    case "file_selected":
      return {
        ...initialState,
        phase: "ready",
        file: action.file,
        previewUrl: action.previewUrl,
      };
    case "file_error":
      return {
        ...initialState,
        phase: "idle",
        error: action.message,
      };
    case "ticket_requested":
      return { ...state, phase: "requesting_ticket", error: null };
    case "ticket_received":
      return {
        ...state,
        phase: "uploading",
        jobId: action.jobId,
        uploadProgress: 0,
        error: null,
      };
    case "upload_progress":
      return {
        ...state,
        phase: "uploading",
        uploadProgress: Math.max(0, Math.min(100, Math.round(action.percent))),
      };
    case "upload_complete":
      return { ...state, phase: "processing", uploadProgress: 100 };
    case "job_updated": {
      const phase: Phase =
        action.job.status === "succeeded"
          ? "succeeded"
          : action.job.status === "failed"
            ? "failed"
            : "processing";
      return {
        ...state,
        phase,
        job: action.job,
        jobId: action.job.id,
        error: phase === "failed" ? state.error : null,
      };
    }
    case "error":
      return {
        ...state,
        phase: state.jobId ? "failed" : state.file ? "ready" : "idle",
        error: action.message,
      };
    case "download_error":
      return { ...state, error: action.message };
    case "job_gone":
      return { ...initialState, error: action.message };
    case "resume":
      return {
        ...state,
        phase: "processing",
        jobId: action.jobId,
        job: null,
        file: null,
        previewUrl: null,
        error: null,
      };
    case "reset":
      return { ...initialState };
  }
}
