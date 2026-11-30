import { describe, expect, it } from "vitest";

import { initialState, isBusy, reducer, type Job } from "../src/lib/state";

const job = {
  id: "7f1c0f7e-6a1e-4f0e-9f4e-2a1d6c3b8e11",
  status: "succeeded",
  progress: 100,
  stage: "done",
  source: {
    filename: "foto.jpg",
    contentType: "image/jpeg",
    bytes: 4_821_337,
    width: 4032,
    height: 3024,
  },
  variants: [],
  error: null,
  createdAt: "2026-11-29T18:00:00Z",
  expiresAt: "2026-11-30T18:00:00Z",
} satisfies Job;

const file = new File(["x"], "foto.jpg", { type: "image/jpeg" });

describe("optimizer reducer", () => {
  it("accepts a valid file and revokes the state on reset", () => {
    const selected = reducer(initialState, {
      type: "file_selected",
      file,
      previewUrl: "blob:preview",
    });
    expect(selected.phase).toBe("ready");
    expect(selected.previewUrl).toBe("blob:preview");
    expect(reducer(selected, { type: "reset" })).toEqual(initialState);
  });

  it("keeps an invalid file out of the state", () => {
    const failed = reducer(initialState, {
      type: "file_error",
      message: "Unsupported format",
    });
    expect(failed.phase).toBe("idle");
    expect(failed.file).toBeNull();
    expect(failed.error).toBe("Unsupported format");
  });

  it("moves through ticket and upload phases", () => {
    let state = reducer(initialState, {
      type: "file_selected",
      file,
      previewUrl: "blob:preview",
    });
    state = reducer(state, { type: "ticket_requested" });
    expect(state.phase).toBe("requesting_ticket");
    state = reducer(state, { type: "ticket_received", jobId: job.id });
    expect(state.phase).toBe("uploading");
    expect(state.jobId).toBe(job.id);
    state = reducer(state, { type: "upload_progress", percent: 42 });
    expect(state.uploadProgress).toBe(42);
    state = reducer(state, { type: "upload_progress", percent: 180 });
    expect(state.uploadProgress).toBe(100);
    state = reducer(state, { type: "upload_complete" });
    expect(state.phase).toBe("processing");
  });

  it("derives the final phase from the job status", () => {
    const success = reducer(
      { ...initialState, phase: "processing", jobId: job.id },
      { type: "job_updated", job },
    );
    expect(success.phase).toBe("succeeded");
    expect(success.job).toEqual(job);

    const failure = reducer(
      { ...initialState, phase: "processing", jobId: job.id },
      { type: "job_updated", job: { ...job, status: "failed", progress: 40 } },
    );
    expect(failure.phase).toBe("failed");
  });

  it("returns to the form when the request fails before a job exists", () => {
    const ready = reducer(
      { ...initialState, phase: "requesting_ticket", file },
      { type: "error", message: "network" },
    );
    expect(ready.phase).toBe("ready");
    expect(ready.file).toBe(file);
  });

  it("fails hard when a job already exists", () => {
    const failed = reducer(
      { ...initialState, phase: "uploading", jobId: job.id, file },
      { type: "error", message: "upload" },
    );
    expect(failed.phase).toBe("failed");
  });

  it("drops a gone job back to an empty state", () => {
    const gone = reducer(
      { ...initialState, phase: "processing", jobId: job.id },
      { type: "job_gone", message: "expired" },
    );
    expect(gone).toEqual({ ...initialState, error: "expired" });
  });

  it("marks only active phases as busy", () => {
    expect(isBusy({ ...initialState, phase: "uploading" })).toBe(true);
    expect(isBusy({ ...initialState, phase: "ready" })).toBe(false);
  });
});
