import { createReadStream } from "node:fs";
import { readFile, stat } from "node:fs/promises";
import { createServer } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  buildCloudFrontEvent,
  loadPublicKey,
  runCloudFrontFunction,
  SignedUrlError,
  verifySignedRequest,
} from "./lib.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));

const config = {
  port: Number(process.env.EDGE_PORT ?? 8080),
  apiUrl: (process.env.EDGE_API_URL ?? "http://api:8000").replace(/\/+$/, ""),
  s3Url: (process.env.EDGE_S3_URL ?? "http://floci:4566").replace(/\/+$/, ""),
  outputsBucket: process.env.EDGE_OUTPUTS_BUCKET ?? "imgopt-outputs-local",
  siteBucket: process.env.EDGE_SITE_BUCKET ?? "imgopt-site-local",
  siteDir: process.env.EDGE_SITE_DIR ?? "/site",
  siteMode: process.env.EDGE_SITE_MODE ?? "filesystem",
  baseUrl: (process.env.EDGE_CLOUDFRONT_BASE_URL ?? `http://localhost:${process.env.EDGE_PORT ?? 8080}`).replace(
    /\/+$/,
    "",
  ),
  keyPairId: process.env.EDGE_KEY_PAIR_ID ?? "K-LOCAL",
  publicKeyPath: process.env.EDGE_PUBLIC_KEY_PATH ?? "/keys/public.pem",
  routerPath: process.env.EDGE_ROUTER_PATH ?? path.join(here, "router.js"),
  filesPath: process.env.EDGE_FILES_PATH ?? path.join(here, "files.js"),
};

const contentTypes = {
  ".avif": "image/avif",
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".ico": "image/x-icon",
  ".jpeg": "image/jpeg",
  ".jpg": "image/jpeg",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".map": "application/json; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".txt": "text/plain; charset=utf-8",
  ".webmanifest": "application/manifest+json",
  ".webp": "image/webp",
  ".woff2": "font/woff2",
  ".xml": "application/xml; charset=utf-8",
};

const [routerSource, filesSource, publicKey] = await Promise.all([
  readFile(config.routerPath, "utf8"),
  readFile(config.filesPath, "utf8"),
  readPublicKeyWithRetry(config.publicKeyPath),
]);

async function readPublicKeyWithRetry(keyPath, attempts = 120) {
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      return loadPublicKey(await readFile(keyPath, "utf8"));
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
  }
  throw new Error(`Public key not found at ${keyPath}`);
}

function securityHeaders(response, { https = false } = {}) {
  response.setHeader("x-content-type-options", "nosniff");
  response.setHeader("x-frame-options", "DENY");
  response.setHeader("referrer-policy", "strict-origin-when-cross-origin");
  response.setHeader("permissions-policy", "camera=(), microphone=(), geolocation=()");
  response.setHeader("cross-origin-opener-policy", "same-origin");
  if (https) {
    response.setHeader("strict-transport-security", "max-age=31536000; includeSubDomains");
  }
}

function redactPath(rawPath) {
  try {
    const parsed = new URL(rawPath ?? "/", config.baseUrl);
    for (const name of ["Policy", "Signature", "Key-Pair-Id"]) {
      if (parsed.searchParams.has(name)) parsed.searchParams.set(name, "[redacted]");
    }
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return rawPath;
  }
}

function logRequest(request, response, startedAt) {
  const line = JSON.stringify({
    time: new Date().toISOString(),
    method: request.method,
    path: redactPath(request.url),
    status: response.statusCode,
    durationMs: Date.now() - startedAt,
  });
  console.log(line);
}

async function readBody(request, limit = 10 * 1024 * 1024) {
  const chunks = [];
  let length = 0;
  for await (const chunk of request) {
    length += chunk.length;
    if (length > limit) throw new Error("request_too_large");
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

async function proxyApi(request, response, url) {
  const headers = { ...request.headers };
  delete headers.host;
  delete headers.connection;
  delete headers["content-length"];
  delete headers["accept-encoding"];

  const forwardedFor = request.headers["x-forwarded-for"];
  headers["x-forwarded-for"] = forwardedFor ?? request.socket.remoteAddress ?? "127.0.0.1";
  headers["x-forwarded-proto"] = "http";
  headers["x-forwarded-host"] = request.headers.host ?? `localhost:${config.port}`;

  const hasBody = !["GET", "HEAD"].includes(request.method ?? "GET");
  const body = hasBody ? await readBody(request) : undefined;

  const upstream = await fetch(`${config.apiUrl}${url.pathname}${url.search}`, {
    method: request.method,
    headers,
    body,
  });

  const responseBody = Buffer.from(await upstream.arrayBuffer());
  response.statusCode = upstream.status;
  for (const [name, value] of upstream.headers) {
    if (["connection", "transfer-encoding", "content-encoding", "content-length"].includes(name)) {
      continue;
    }
    response.setHeader(name, value);
  }
  response.setHeader("content-length", responseBody.length);
  if (request.method === "HEAD") response.end();
  else response.end(responseBody);
}

function signedResource(url) {
  return `${config.baseUrl}${url.pathname}`;
}

function outputKey(uri) {
  if (!uri.startsWith("/outputs/")) throw new SignedUrlError("invalid_output_path");
  const normalised = path.posix.normalize(uri);
  if (!normalised.startsWith("/outputs/") || normalised.includes("..")) {
    throw new SignedUrlError("invalid_output_path");
  }
  return normalised;
}

async function serveSignedFile(request, response, url) {
  if (!["GET", "HEAD"].includes(request.method ?? "GET")) {
    response.statusCode = 405;
    response.setHeader("allow", "GET, HEAD");
    response.end("Method Not Allowed");
    return;
  }

  try {
    verifySignedRequest({
      policy: url.searchParams.get("Policy"),
      signature: url.searchParams.get("Signature"),
      keyPairId: url.searchParams.get("Key-Pair-Id"),
      publicKey,
      expectedKeyPairId: config.keyPairId,
      resource: signedResource(url),
    });
  } catch (error) {
    const code = error instanceof SignedUrlError ? error.code : "forbidden";
    response.statusCode = 403;
    response.setHeader("x-imgopt-error", code);
    response.end("Forbidden");
    return;
  }

  const rewritten = runCloudFrontFunction(filesSource, {
    request: { method: request.method, uri: url.pathname, headers: request.headers, querystring: {} },
  });
  const key = outputKey(rewritten?.uri ?? "");
  const encodedKey = key.split("/").map(encodeURIComponent).join("/");
  const upstream = await fetch(`${config.s3Url}/${config.outputsBucket}${encodedKey}`, {
    method: request.method,
  });

  if (!upstream.ok) {
    response.statusCode = upstream.status === 404 ? 404 : 502;
    response.setHeader("x-imgopt-error", "storage_error");
    response.end(response.statusCode === 404 ? "Not Found" : "Bad Gateway");
    return;
  }

  response.statusCode = 200;
  for (const name of ["content-type", "content-disposition", "etag", "content-length"]) {
    const value = upstream.headers.get(name);
    if (value) response.setHeader(name, value);
  }
  response.setHeader("cache-control", "private, max-age=0, no-store");
  if (request.method === "HEAD") {
    response.end();
    return;
  }
  const bytes = Buffer.from(await upstream.arrayBuffer());
  response.end(bytes);
}

function safeSitePath(uri) {
  let decoded;
  try {
    decoded = decodeURIComponent(uri);
  } catch {
    return null;
  }
  if (decoded.includes("\0")) return null;
  const normalised = path.posix.normalize(decoded);
  if (!normalised.startsWith("/")) return null;
  const full = path.join(config.siteDir, normalised);
  const root = path.resolve(config.siteDir);
  const resolved = path.resolve(full);
  if (resolved !== root && !resolved.startsWith(`${root}${path.sep}`)) return null;
  return resolved;
}

async function serveSiteFile(response, request, uri, { statusCode = 200 } = {}) {
  const filePath = safeSitePath(uri);
  if (!filePath) return false;
  try {
    const info = await stat(filePath);
    if (!info.isFile()) return false;
    response.statusCode = statusCode;
    response.setHeader("content-type", contentTypes[path.extname(filePath)] ?? "application/octet-stream");
    response.setHeader("content-length", info.size);
    response.setHeader("cache-control", statusCode === 200 ? "no-cache" : "no-store");
    securityHeaders(response, { https: config.baseUrl.startsWith("https://") });
    if (request.method === "HEAD") response.end();
    else createReadStream(filePath).pipe(response);
    return true;
  } catch {
    return false;
  }
}

async function serveSite(request, response, url) {
  const event = buildCloudFrontEvent({
    method: request.method,
    uri: url.pathname,
    querystring: Object.fromEntries(url.searchParams),
    headers: request.headers,
    clientIp: request.socket.remoteAddress,
  });
  let result;
  try {
    result = runCloudFrontFunction(routerSource, event);
  } catch {
    response.statusCode = 500;
    response.end("Edge function failed");
    return;
  }

  if (result?.statusCode) {
    response.statusCode = result.statusCode;
    for (const [name, header] of Object.entries(result.headers ?? {})) {
      response.setHeader(name, header.value);
    }
    response.end();
    return;
  }

  const uri = result?.uri ?? url.pathname;
  if (config.siteMode === "filesystem") {
    if (await serveSiteFile(response, request, uri)) return;
    if (await serveSiteFile(response, request, "/404.html", { statusCode: 404 })) return;
  } else {
    const encoded = uri.split("/").map(encodeURIComponent).join("/");
    const upstream = await fetch(`${config.s3Url}/${config.siteBucket}${encoded}`, {
      method: request.method,
    });
    if (upstream.status === 404) {
      response.statusCode = 404;
      response.end("Not Found");
      return;
    }
    if (upstream.ok) {
      response.statusCode = 200;
      for (const name of ["content-type", "content-length", "etag"]) {
        const value = upstream.headers.get(name);
        if (value) response.setHeader(name, value);
      }
      response.setHeader("cache-control", "no-cache");
      securityHeaders(response, { https: config.baseUrl.startsWith("https://") });
      if (request.method === "HEAD") response.end();
      else response.end(Buffer.from(await upstream.arrayBuffer()));
      return;
    }
    response.statusCode = 502;
    response.end("Bad Gateway");
    return;
  }

  response.statusCode = 404;
  response.end("Not Found");
}

const server = createServer(async (request, response) => {
  const startedAt = Date.now();
  response.on("finish", () => logRequest(request, response, startedAt));
  const url = new URL(request.url ?? "/", config.baseUrl);

  try {
    if (url.pathname === "/healthz") {
      await proxyApi(request, response, new URL(`/api/v1/healthz${url.search}`, config.apiUrl));
      return;
    }
    if (url.pathname.startsWith("/api/")) {
      await proxyApi(request, response, url);
      return;
    }
    if (url.pathname.startsWith("/files/")) {
      await serveSignedFile(request, response, url);
      return;
    }
    await serveSite(request, response, url);
  } catch (error) {
    console.error(JSON.stringify({ level: "error", message: String(error) }));
    if (!response.headersSent) {
      response.statusCode = 502;
      response.end("Bad Gateway");
    }
  }
});

server.listen(config.port, "0.0.0.0", () => {
  console.log(
    JSON.stringify({
      level: "info",
      message: "imgopt local edge listening",
      port: config.port,
      api: config.apiUrl,
      s3: config.s3Url,
      baseUrl: config.baseUrl,
      siteMode: config.siteMode,
    }),
  );
});

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    server.close(() => process.exit(0));
  });
}
