#!/usr/bin/env node
// Renders docs/architecture/*.drawio to PNG (2x) next to the source file.
// Uses the draw.io viewer in headless Chrome/Edge; only the diagram XML goes
// into the URL fragment. The result is trimmed to the drawing and padded.
//
// Requires Chrome or Edge (or CHROME_PATH) and `sharp` installed in this
// folder (`npm install`). Adapted from the portfolio's render-png.mjs.

import { execFileSync } from "node:child_process";
import {
  existsSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateRawSync } from "node:zlib";

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = resolve(__dirname, "..", "..");
const srcDir = join(root, "docs", "architecture");
const outDir = srcDir;

const require = createRequire(import.meta.url);
const sharp = require("sharp");

function findBrowser() {
  const pf = process.env.PROGRAMFILES ?? "C:\\Program Files";
  const pf86 = process.env["PROGRAMFILES(X86)"] ?? "C:\\Program Files (x86)";
  const local = process.env.LOCALAPPDATA ?? "";
  return (
    [
      process.env.CHROME_PATH,
      join(pf, "Google", "Chrome", "Application", "chrome.exe"),
      join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
      join(local, "Google", "Chrome", "Application", "chrome.exe"),
      join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
      "/usr/bin/google-chrome",
      "/usr/bin/chromium",
    ].find((c) => c && existsSync(c)) ?? null
  );
}

const browser = findBrowser();
if (!browser) {
  console.error("No Chrome/Edge found. Set CHROME_PATH.");
  process.exit(1);
}

const work = mkdtempSync(join(tmpdir(), "diagram-render-"));
const sizes = {};

try {
  for (const file of readdirSync(srcDir).filter((f) => f.endsWith(".drawio"))) {
    const name = file.replace(/\.drawio$/, "");
    const xml = readFileSync(join(srcDir, file), "utf8");
    const sheet = xml.match(/id="sheet"[\s\S]*?width="(\d+)" height="(\d+)"/);
    const w = Number(sheet?.[1] ?? 1300);
    const h = Number(sheet?.[2] ?? 700);
    const payload = deflateRawSync(
      Buffer.from(encodeURIComponent(xml))
    ).toString("base64");
    const url = `https://viewer.diagrams.net/?lightbox=0&nav=0&toolbar=&border=0#R${payload}`;
    const raw = join(work, `${name}.png`);
    execFileSync(
      browser,
      [
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        `--user-data-dir=${join(work, "profile-" + name)}`,
        "--hide-scrollbars",
        "--force-device-scale-factor=2",
        `--window-size=${w},${h}`,
        "--virtual-time-budget=20000",
        `--screenshot=${raw}`,
        url,
      ],
      { stdio: "pipe" }
    );
    const padded = await sharp(raw)
      .trim({ background: "#ffffff", threshold: 8 })
      .extend({
        top: 48,
        bottom: 48,
        left: 48,
        right: 48,
        background: "#ffffff",
      })
      .png({ compressionLevel: 9 })
      .toBuffer();
    writeFileSync(join(outDir, `${name}.png`), padded);
    const meta = await sharp(padded).metadata();
    sizes[name] = { width: meta.width, height: meta.height };
    console.log(`docs/architecture/${name}.png ${meta.width}x${meta.height}`);
  }
  writeFileSync(
    join(__dirname, "sizes.json"),
    JSON.stringify(sizes, null, 2) + "\n"
  );
} finally {
  rmSync(work, { recursive: true, force: true });
}
