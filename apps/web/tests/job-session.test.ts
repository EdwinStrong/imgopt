import { afterEach, describe, expect, it, vi } from "vitest";

import { hasStoredJobSession, parseJobSession } from "../src/lib/job-session";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("hasStoredJobSession", () => {
  it("distinguishes an absent session from an unreadable one", () => {
    vi.stubGlobal("sessionStorage", { getItem: () => "legacy" });
    expect(hasStoredJobSession("job")).toBe(true);

    vi.stubGlobal("sessionStorage", { getItem: () => null });
    expect(hasStoredJobSession("job")).toBe(false);

    vi.stubGlobal("sessionStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
    });
    expect(hasStoredJobSession("job")).toBe(false);
  });
});

describe("parseJobSession", () => {
  it("parses a stored session", () => {
    expect(parseJobSession('{"jobId":"j","accessToken":"t"}')).toEqual({
      jobId: "j",
      accessToken: "t",
    });
  });

  it("rejects the legacy plain job id", () => {
    expect(parseJobSession("41fe6c0b-5097-402b-b4fe-4ecbfcc12ef1")).toBeNull();
  });

  it("rejects an incomplete or malformed value", () => {
    expect(parseJobSession('{"jobId":"j"}')).toBeNull();
    expect(parseJobSession("{")).toBeNull();
    expect(parseJobSession("")).toBeNull();
  });
});
