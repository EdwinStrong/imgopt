import { createPublicKey, verify as verifySignature } from "node:crypto";
import vm from "node:vm";

export class SignedUrlError extends Error {
  constructor(code, message = "Forbidden") {
    super(message);
    this.name = "SignedUrlError";
    this.code = code;
    this.status = 403;
  }
}

function base64UrlToBuffer(value) {
  const normalised = value.replaceAll("-", "+").replaceAll("~", "/").replaceAll("_", "=");
  const padding = normalised.length % 4 === 0 ? "" : "=".repeat(4 - (normalised.length % 4));
  return Buffer.from(normalised + padding, "base64");
}

export function loadPublicKey(pem) {
  return createPublicKey(pem);
}

export function clientIpFromRequest(request) {
  const address = request.socket?.remoteAddress;
  if (!address) return "127.0.0.1";
  return address.startsWith("::ffff:") ? address.slice(7) : address;
}

export function proxyHeaders(request, { port = 8080 } = {}) {
  const incoming = request.headers ?? {};
  const headers = { ...incoming };
  for (const name of [
    "host",
    "connection",
    "content-length",
    "accept-encoding",
    "cf-connecting-ip",
  ]) {
    delete headers[name];
  }

  const clientIp = clientIpFromRequest(request);
  headers["cf-connecting-ip"] = clientIp;
  headers["x-forwarded-for"] = clientIp;
  headers["x-forwarded-proto"] = "http";
  headers["x-forwarded-host"] = incoming.host ?? `localhost:${port}`;
  return headers;
}

function statements(policy) {
  if (Array.isArray(policy.Statement)) return policy.Statement;
  if (policy.Statement) return [policy.Statement];
  return [];
}

function resourceMatches(pattern, resource) {
  if (pattern === resource) return true;
  const escaped = pattern.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replaceAll("*", ".*");
  return new RegExp(`^${escaped}$`).test(resource);
}

function epoch(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function verifySignedRequest({
  policy,
  signature,
  keyPairId,
  publicKey,
  expectedKeyPairId,
  resource,
  nowSeconds = Math.floor(Date.now() / 1000),
}) {
  if (!policy || !signature || !keyPairId) {
    throw new SignedUrlError("missing_signature");
  }
  if (keyPairId !== expectedKeyPairId) {
    throw new SignedUrlError("unknown_key_pair");
  }

  let valid = false;
  let policyBytes;
  try {
    policyBytes = base64UrlToBuffer(policy);
    valid = verifySignature(
      "RSA-SHA1",
      policyBytes,
      publicKey,
      base64UrlToBuffer(signature),
    );
  } catch {
    throw new SignedUrlError("invalid_signature");
  }
  if (!valid) {
    throw new SignedUrlError("invalid_signature");
  }

  let decoded;
  try {
    decoded = JSON.parse(policyBytes.toString("utf8"));
  } catch {
    throw new SignedUrlError("invalid_policy");
  }

  const candidates = statements(decoded);
  if (candidates.length === 0) {
    throw new SignedUrlError("empty_policy");
  }

  const allowed = candidates.some((statement) => {
    const resources = Array.isArray(statement.Resource)
      ? statement.Resource
      : [statement.Resource];
    if (!resources.some((pattern) => typeof pattern === "string" && resourceMatches(pattern, resource))) {
      return false;
    }
    const lessThan = epoch(statement.Condition?.DateLessThan?.["AWS:EpochTime"]);
    if (lessThan === null || nowSeconds >= lessThan) return false;
    const greaterThan = epoch(statement.Condition?.DateGreaterThan?.["AWS:EpochTime"]);
    if (greaterThan !== null && nowSeconds < greaterThan) return false;
    return true;
  });

  if (!allowed) {
    throw new SignedUrlError("policy_rejected");
  }
}

export function buildCloudFrontEvent(request) {
  const headers = {};
  for (const [name, value] of Object.entries(request.headers ?? {})) {
    const normalised = Array.isArray(value) ? value[0] : value;
    if (normalised !== undefined) headers[name.toLowerCase()] = { value: String(normalised) };
  }
  const querystring = {};
  for (const [name, value] of Object.entries(request.querystring ?? {})) {
    querystring[name] = { value: String(value) };
  }
  return {
    version: "1.0",
    context: { eventType: "viewer-request" },
    viewer: { ip: request.clientIp ?? "127.0.0.1" },
    request: {
      method: request.method ?? "GET",
      uri: request.uri ?? "/",
      querystring,
      headers,
    },
  };
}

export function runCloudFrontFunction(source, event, { timeout = 1000 } = {}) {
  const context = vm.createContext({ event });
  const result = vm.runInContext(`${source}\n;handler(event);`, context, { timeout });
  return structuredClone(result);
}
