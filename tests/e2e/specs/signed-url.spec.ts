import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

const fixture = path.join(process.cwd(), "tests", "e2e", "fixtures", "sample.png");

interface UploadTicket {
  jobId: string;
  accessToken: string;
  upload: {
    url: string;
    fields?: Record<string, string>;
  };
}

interface JobResponse {
  status: string;
  source: { bytes: number };
  variants: Array<{ id: string; bytes: number }>;
}

test("presigned upload reaches the worker and signed URLs reject tampering", async ({
  request,
}) => {
  const file = fs.readFileSync(fixture);
  const body = JSON.stringify({
    filename: "sample.png",
    contentType: "image/png",
    bytes: file.length,
    tool: "optimize",
  });
  const bodyHash = crypto.createHash("sha256").update(body).digest("hex");

  const ticketResponse = await request.post("/api/v1/uploads", {
    data: body,
    headers: {
      "content-type": "application/json",
      "CF-Turnstile-Response": "local-development-token",
      "x-amz-content-sha256": bodyHash,
    },
  });
  expect(ticketResponse.status()).toBe(201);
  const ticket = (await ticketResponse.json()) as UploadTicket;

  const uploadResponse = await request.post(ticket.upload.url, {
    multipart: {
      ...(ticket.upload.fields ?? {}),
      file: {
        name: "sample.png",
        mimeType: "image/png",
        buffer: file,
      },
    },
  });
  expect([200, 204]).toContain(uploadResponse.status());

  let job: JobResponse | null = null;
  await expect
    .poll(
      async () => {
        const response = await request.get(`/api/v1/jobs/${ticket.jobId}`, {
          headers: { "X-Imgopt-Job-Token": ticket.accessToken },
        });
        if (response.status() !== 200) return `http_${response.status()}`;
        job = (await response.json()) as JobResponse;
        return job.status;
      },
      { timeout: 180_000, intervals: [500, 1_000, 2_000] },
    )
    .toBe("succeeded");

  const finished = job as unknown as JobResponse;
  expect(finished.variants).toHaveLength(3);
  const optimized = finished.variants.find((variant) => variant.id === "optimized");
  expect(optimized).toBeTruthy();
  expect(optimized!.bytes).toBeLessThanOrEqual(finished.source.bytes);

  const ticketResponseDownload = await request.get(
    `/api/v1/jobs/${ticket.jobId}/download/optimized`,
    { headers: { "X-Imgopt-Job-Token": ticket.accessToken } },
  );
  expect(ticketResponseDownload.status()).toBe(200);
  const { url } = (await ticketResponseDownload.json()) as { url: string };

  const download = await request.get(url);
  expect(download.status()).toBe(200);
  expect((await download.body()).length).toBeGreaterThan(0);

  const tampered = new URL(url);
  const signature = tampered.searchParams.get("Signature");
  expect(signature).toBeTruthy();
  const replacement = signature!.startsWith("A") ? "B" : "A";
  tampered.searchParams.set("Signature", replacement + signature!.slice(1));

  const denied = await request.get(tampered.toString());
  expect(denied.status()).toBe(403);
  expect(denied.headers()["x-imgopt-error"]).toBeTruthy();
});
