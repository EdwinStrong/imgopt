import fs from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

const fixture = path.join(process.cwd(), "tests", "e2e", "fixtures", "ocr-text.pdf");

test("uploads a PDF to OCR and downloads Markdown and JSON", async ({ page }) => {
  const configLoaded = page.waitForResponse((response) =>
    response.url().includes("/api/v1/ocr/config"),
  );
  await page.goto("/es/ocr");
  await configLoaded;

  await page.setInputFiles("#ocr-file", fixture);
  const submit = page.locator('form button[type="submit"]');
  await expect(submit).toBeEnabled();
  await submit.click();

  const results = page.locator('section[aria-labelledby="ocr-results-title"]');
  await expect(results).toBeVisible({ timeout: 240_000 });
  await expect(results.locator("pre.md-sample")).toContainText("CONSTITUCION");

  for (const name of ["Markdown", "JSON"]) {
    const downloadPromise = page.waitForEvent("download", { timeout: 60_000 });
    await results.getByRole("button", { name: new RegExp(name) }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/\.(md|json)$/);
    const filePath = await download.path();
    expect(filePath).toBeTruthy();
    expect(fs.statSync(filePath as string).size).toBeGreaterThan(0);
  }

  // The optimizer input must survive the OCR -> optimizer navigation.
  await page.locator('header nav a[href="/es/optimize/"]').click();
  await expect(page).toHaveURL(/\/es\/optimize\/$/);
  await expect(page.locator("#optimizer")).toBeVisible();
  await expect(page.locator(".rise-delay-1")).toHaveCSS("opacity", "1");
});
