import { describe, expect, it } from "vitest";

import { parseJobSession } from "../src/lib/job-session";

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
