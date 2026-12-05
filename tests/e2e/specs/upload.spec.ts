import fs from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

const fixture = path.join(process.cwd(), "tests", "e2e", "fixtures", "sample.png");

test("uploads a PNG and downloads a signed variant", async ({ page }) => {
  // The island fetches its limits on mount; waiting for that response avoids
  // selecting a file before React has attached the change handler.
  const configLoaded = page.waitForResponse((response) =>
    response.url().includes("/api/v1/config"),
  );
  await page.goto("/es/optimize/");
  await configLoaded;

  await page.setInputFiles("#image-file", fixture);
  const submit = page.locator('form button[type="submit"]');
  await expect(submit).toBeEnabled();
  await submit.click();

  const results = page.locator('section[aria-labelledby="results-title"]');
  await expect(results).toBeVisible({ timeout: 180_000 });

  const variants = results.locator("ul > li");
  await expect(variants).toHaveCount(3);

  const downloadPromise = page.waitForEvent("download", { timeout: 60_000 });
  await variants.first().getByRole("button").click();
  const download = await downloadPromise;

  expect(download.suggestedFilename()).toMatch(
    /^sample-(optimized|avif|thumb)\.(jpg|png|webp|avif)$/,
  );
  const filePath = await download.path();
  expect(filePath).toBeTruthy();
  expect(fs.statSync(filePath as string).size).toBeGreaterThan(0);
});

test("compares the original and the optimized image", async ({ page }) => {
  const configLoaded = page.waitForResponse((response) =>
    response.url().includes("/api/v1/config"),
  );
  await page.goto("/es/optimize/");
  await configLoaded;

  await page.setInputFiles("#image-file", fixture);
  const submit = page.locator('form button[type="submit"]');
  await expect(submit).toBeEnabled();
  await submit.click();

  const results = page.locator('section[aria-labelledby="results-title"]');
  await expect(results).toBeVisible({ timeout: 180_000 });

  const compare = results.locator(".compare");
  await expect(compare).toBeVisible({ timeout: 30_000 });

  const slider = compare.getByRole("slider");
  await expect(slider).toHaveValue("50");
  await slider.fill("25");
  await expect(slider).toHaveValue("25");
});
