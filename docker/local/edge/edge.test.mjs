import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  buildCloudFrontEvent,
  clientIpFromRequest,
  loadPublicKey,
  proxyHeaders,
  runCloudFrontFunction,
  SignedUrlError,
  verifySignedRequest,
} from "./lib.mjs";

const functionsDir = fileURLToPath(new URL("../../../infra/modules/edge/", import.meta.url));

function cloudFrontBase64(value) {
  return Buffer.from(value)
    .toString("base64")
    .replaceAll("+", "-")
    .replaceAll("=", "_")
    .replaceAll("/", "~");
}

function keys() {
  const { privateKey, publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
  return {
    privatePem: privateKey.export({ type: "pkcs8", format: "pem" }).toString(),
    publicKey: loadPublicKey(publicKey.export({ type: "spki", format: "pem" }).toString()),
    privateKey,
  };
}

function signedPolicy(privateKey, { resource, expiresAt, keyPairId = "K-LOCAL" }) {
  const policy = JSON.stringify({
    Statement: [
      {
        Resource: resource,
        Condition: { DateLessThan: { "AWS:EpochTime": expiresAt } },
      },
    ],
  });
  const encoded = cloudFrontBase64(policy);
  const signature = cloudFrontBase64(sign("RSA-SHA1", Buffer.from(policy), privateKey));
  return { policy: encoded, signature, keyPairId };
}

test("valid CloudFront signature is accepted", () => {
  const { privateKey, publicKey } = keys();
  const ticket = signedPolicy(privateKey, {
    resource: "http://localhost:8080/files/outputs/job/avif",
    expiresAt: 2_000,
  });

  assert.doesNotThrow(() =>
    verifySignedRequest({
      ...ticket,
      publicKey,
      expectedKeyPairId: "K-LOCAL",
      resource: "http://localhost:8080/files/outputs/job/avif",
      nowSeconds: 1_000,
    }),
  );
});

test("tampered policy is refused", () => {
  const { privateKey, publicKey } = keys();
  const ticket = signedPolicy(privateKey, {
    resource: "http://localhost:8080/files/outputs/job/avif",
    expiresAt: 2_000,
  });

  assert.throws(
    () =>
      verifySignedRequest({
        ...ticket,
        policy: cloudFrontBase64(
          JSON.stringify({
            Statement: [
              {
                Resource: "http://localhost:8080/files/outputs/job/png",
                Condition: { DateLessThan: { "AWS:EpochTime": 2_000 } },
              },
            ],
          }),
        ),
        publicKey,
        expectedKeyPairId: "K-LOCAL",
        resource: "http://localhost:8080/files/outputs/job/avif",
        nowSeconds: 1_000,
      }),
    SignedUrlError,
  );
});

test("expired and wrong-key-pair signatures are refused", () => {
  const { privateKey, publicKey } = keys();
  const ticket = signedPolicy(privateKey, {
    resource: "http://localhost:8080/files/outputs/job/avif",
    expiresAt: 1_000,
  });

  assert.throws(
    () =>
      verifySignedRequest({
        ...ticket,
        publicKey,
        expectedKeyPairId: "K-LOCAL",
        resource: "http://localhost:8080/files/outputs/job/avif",
        nowSeconds: 1_000,
      }),
    SignedUrlError,
  );

  assert.throws(
    () =>
      verifySignedRequest({
        ...ticket,
        keyPairId: "K-OTHER",
        publicKey,
        expectedKeyPairId: "K-LOCAL",
        resource: "http://localhost:8080/files/outputs/job/avif",
        nowSeconds: 500,
      }),
    SignedUrlError,
  );
});

test("wildcard resources follow CloudFront policy matching", () => {
  const { privateKey, publicKey } = keys();
  const ticket = signedPolicy(privateKey, {
    resource: "http://localhost:8080/files/outputs/*",
    expiresAt: 2_000,
  });

  assert.doesNotThrow(() =>
    verifySignedRequest({
      ...ticket,
      publicKey,
      expectedKeyPairId: "K-LOCAL",
      resource: "http://localhost:8080/files/outputs/job/avif",
      nowSeconds: 1_000,
    }),
  );
});

test("router.js redirects the root by language and rewrites directory URLs", async () => {
  const source = await readFile(`${functionsDir}/router.js`, "utf8");

  const spanish = runCloudFrontFunction(
    source,
    buildCloudFrontEvent({ method: "GET", uri: "/", headers: { "accept-language": "es-ES" } }),
  );
  assert.equal(spanish.statusCode, 302);
  assert.equal(spanish.headers.location.value, "/es/");

  const english = runCloudFrontFunction(
    source,
    buildCloudFrontEvent({ method: "GET", uri: "/", headers: { "accept-language": "en-US" } }),
  );
  assert.equal(english.headers.location.value, "/en/");

  const page = runCloudFrontFunction(
    source,
    buildCloudFrontEvent({ method: "GET", uri: "/es/", headers: {} }),
  );
  assert.equal(page.uri, "/es/index.html");

  const nested = runCloudFrontFunction(
    source,
    buildCloudFrontEvent({ method: "GET", uri: "/en/privacy", headers: {} }),
  );
  assert.equal(nested.uri, "/en/privacy/index.html");
});

test("origin_auth.js accepts the shared secret and rejects everything else", async () => {
  const source = await readFile(`${functionsDir}/origin_auth.js`, "utf8");
  const rendered = source.replaceAll("__ORIGIN_SECRET__", "test-origin-secret");

  const allowed = runCloudFrontFunction(
    rendered,
    buildCloudFrontEvent({
      method: "POST",
      uri: "/api/v1/uploads",
      headers: { "x-imgopt-origin-auth": "test-origin-secret" },
    }),
  );
  assert.equal(allowed.uri, "/api/v1/uploads");

  for (const headers of [{}, { "x-imgopt-origin-auth": "wrong" }]) {
    const blocked = runCloudFrontFunction(
      rendered,
      buildCloudFrontEvent({ method: "POST", uri: "/api/v1/uploads", headers }),
    );
    assert.equal(blocked.statusCode, 403);
    assert.equal(blocked.headers["content-type"].value, "application/problem+json");
    assert.equal(JSON.parse(blocked.body).status, 403);
  }
});

test("local edge replaces a spoofed CF-Connecting-IP with the socket address", () => {
  assert.equal(
    clientIpFromRequest({ socket: { remoteAddress: "::ffff:203.0.113.9" } }),
    "203.0.113.9",
  );
  assert.equal(
    clientIpFromRequest({ socket: { remoteAddress: "2001:db8::1" } }),
    "2001:db8::1",
  );
  assert.equal(clientIpFromRequest({}), "127.0.0.1");

  const headers = proxyHeaders({
    headers: {
      host: "localhost:8080",
      "cf-connecting-ip": "198.51.100.99",
      "content-length": "12",
    },
    socket: { remoteAddress: "::ffff:203.0.113.9" },
  });

  assert.equal(headers["cf-connecting-ip"], "203.0.113.9");
  assert.equal(headers["x-forwarded-proto"], "http");
  assert.equal(headers["x-forwarded-host"], "localhost:8080");
  assert.equal(headers.host, undefined);
  assert.equal(headers["content-length"], undefined);
});

test("files.js removes the /files prefix", async () => {
  const source = await readFile(`${functionsDir}/files.js`, "utf8");
  const result = runCloudFrontFunction(source, {
    request: { method: "GET", uri: "/files/outputs/job/avif", headers: {}, querystring: {} },
  });
  assert.equal(result.uri, "/outputs/job/avif");
});
