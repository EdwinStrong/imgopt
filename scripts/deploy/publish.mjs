#!/usr/bin/env node
// Publishes apps/web/dist to S3 and invalidates CloudFront.
// Adapted from the portfolio publish script, but reads everything from CLI
// flags / environment variables instead of CloudFormation outputs.
//
// Usage:
//   node scripts/deploy/publish.mjs --bucket imgopt-site-dev \
//     --distribution-id E1234567890 --dir apps/web/dist
//
// Long-lived assets (_astro/*) are immutable; HTML is always revalidated.

import { randomUUID } from "node:crypto";
import { readFile, readdir } from "node:fs/promises";
import { extname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

import {
  CloudFrontClient,
  CreateInvalidationCommand,
} from "@aws-sdk/client-cloudfront";
import { PutObjectCommand, S3Client } from "@aws-sdk/client-s3";
import mime from "mime-types";

const ROOT = resolve(fileURLToPath(new URL("../..", import.meta.url)));

function parseArgs(argv) {
  const args = {};
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith("--")) continue;
    const name = token.slice(2);
    const next = argv[index + 1];
    if (!next || next.startsWith("--")) {
      args[name] = true;
    } else {
      args[name] = next;
      index += 1;
    }
  }
  return args;
}

async function walk(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...(await walk(path)));
    } else if (entry.isFile()) {
      files.push(path);
    }
  }
  return files;
}

function cacheControlFor(key) {
  if (key.endsWith(".html")) return "no-cache, must-revalidate";
  if (key.startsWith("_astro/")) return "public, max-age=31536000, immutable";
  return "public, max-age=3600";
}

function contentTypeFor(file, key) {
  if (key.endsWith(".html")) return "text/html; charset=utf-8";
  return mime.lookup(file) || "application/octet-stream";
}

async function runPool(items, concurrency, worker) {
  let cursor = 0;
  const runners = Array.from({ length: concurrency }, async () => {
    while (cursor < items.length) {
      const index = cursor;
      cursor += 1;
      await worker(items[index], index);
    }
  });
  await Promise.all(runners);
}

const args = parseArgs(process.argv.slice(2));
const bucket = args.bucket ?? process.env.WEB_BUCKET;
const distributionId = args["distribution-id"] ?? process.env.CLOUDFRONT_DISTRIBUTION_ID;
const directory = resolve(ROOT, args.dir ?? "apps/web/dist");
const dryRun = Boolean(args["dry-run"]);
const skipInvalidation = Boolean(args["skip-invalidation"]);
const region = process.env.AWS_REGION ?? "us-east-1";

if (!bucket) {
  console.error("Missing --bucket (or WEB_BUCKET).");
  process.exit(1);
}
if (!distributionId && !skipInvalidation) {
  console.error("Missing --distribution-id (or CLOUDFRONT_DISTRIBUTION_ID).");
  process.exit(1);
}

const files = await walk(directory);
if (!files.length) {
  console.error(`No files found in ${directory}. Run the web build first.`);
  process.exit(1);
}

const s3 = new S3Client({ region });
let uploaded = 0;

await runPool(files, 8, async (file) => {
  const key = relative(directory, file).split(sep).join("/");
  if (dryRun) {
    console.log(`[dry-run] ${key}`);
    return;
  }
  await s3.send(
    new PutObjectCommand({
      Bucket: bucket,
      Key: key,
      Body: await readFile(file),
      ContentType: contentTypeFor(file, key),
      CacheControl: cacheControlFor(key),
    }),
  );
  uploaded += 1;
  console.log(`uploaded ${key}`);
});

if (dryRun) {
  console.log(`[dry-run] ${files.length} files would be published to ${bucket}.`);
  process.exit(0);
}

console.log(`Published ${uploaded} files to s3://${bucket}.`);

if (!skipInvalidation && distributionId) {
  const cloudfront = new CloudFrontClient({ region: "us-east-1" });
  await cloudfront.send(
    new CreateInvalidationCommand({
      DistributionId: distributionId,
      InvalidationBatch: {
        CallerReference: `imgopt-${Date.now()}-${randomUUID()}`,
        Paths: { Quantity: 1, Items: ["/*"] },
      },
    }),
  );
  console.log(`Invalidated /* on ${distributionId}.`);
}
