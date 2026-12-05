import { describe, expect, it } from "vitest";

import {
  downloadLabel,
  formatBytes,
  formatConfidence,
  formatPercent,
  savingsLabel,
} from "../src/lib/format";

describe("formatBytes", () => {
  it("handles zero and bytes", () => {
    expect(formatBytes(0, "es")).toBe("0 B");
    expect(formatBytes(512, "en")).toBe("512 B");
  });

  it("uses binary units with locale formatting", () => {
    expect(formatBytes(1024, "en")).toBe("1 KB");
    expect(formatBytes(1_572_864, "en")).toBe("1.5 MB");
    expect(formatBytes(1_572_864, "es")).toBe("1,5 MB");
  });
});

describe("formatPercent", () => {
  it("keeps one decimal below ten percent", () => {
    expect(formatPercent(7.25)).toBe("7.3");
    expect(formatPercent(70.5)).toBe("71");
    expect(formatPercent(-1)).toBe("0");
  });
});

describe("formatConfidence", () => {
  it("always keeps two decimals", () => {
    expect(formatConfidence(0.9912)).toBe("99.12%");
    expect(formatConfidence(1)).toBe("100.00%");
  });
});

describe("templates", () => {
  it("replaces the savings placeholder", () => {
    expect(savingsLabel("{{percent}}% smaller", 87.3)).toBe("87% smaller");
  });

  it("replaces the download placeholder", () => {
    expect(downloadLabel("Download {{name}}", "foto-avif.avif")).toBe(
      "Download foto-avif.avif",
    );
  });
});
