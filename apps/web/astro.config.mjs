import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

import react from "@astrojs/react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, envField } from "astro/config";
import { loadEnv } from "vite";

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, "../..");

// The monorepo keeps one .env at the root. Astro would only look in apps/web,
// so copy the public values into process.env before the env schema is
// validated. Deployment workflows set these variables directly.
const rootEnv = loadEnv(process.env.NODE_ENV ?? "development", repoRoot, "");
for (const key of [
  "PUBLIC_TURNSTILE_SITE_KEY",
  "PUBLIC_TURNSTILE_DISABLED",
  "PUBLIC_API_BASE_URL",
  "PUBLIC_S3_ORIGIN",
]) {
  if (!process.env[key] && rootEnv[key]) {
    process.env[key] = rootEnv[key];
  }
}

const publicApiBaseUrl = process.env.PUBLIC_API_BASE_URL || rootEnv.PUBLIC_API_BASE_URL || "";
const publicS3Origin = (process.env.PUBLIC_S3_ORIGIN || rootEnv.PUBLIC_S3_ORIGIN || "").replace(
  /\/+$/,
  "",
);
const apiOrigin = publicApiBaseUrl ? new URL(publicApiBaseUrl).origin : "";
const connectSources = [
  "'self'",
  "https://challenges.cloudflare.com",
  "https://*.s3.amazonaws.com",
  "https://*.s3.us-east-1.amazonaws.com",
  ...(apiOrigin ? [apiOrigin] : []),
  ...(publicS3Origin ? [publicS3Origin] : []),
].join(" ");
const localHttp =
  apiOrigin.startsWith("http://localhost") ||
  apiOrigin.startsWith("http://127.0.0.1") ||
  publicS3Origin.startsWith("http://localhost") ||
  publicS3Origin.startsWith("http://127.0.0.1");
const imgSources = ["'self'", "data:", "blob:", ...(publicS3Origin ? [publicS3Origin] : [])].join(
  " ",
);
const cspDirectives = [
  "default-src 'self'",
  `img-src ${imgSources}`,
  "font-src 'self'",
  `connect-src ${connectSources}`,
  "frame-src https://challenges.cloudflare.com",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "manifest-src 'self'",
  ...(localHttp ? [] : ["upgrade-insecure-requests"]),
];

export default defineConfig({
  site: "https://img.edwinpacheco.me",
  output: "static",
  markdown: {
    syntaxHighlight: false,
  },
  integrations: [react()],
  vite: {
    envDir: repoRoot,
    plugins: [tailwindcss()],
    server: {
      proxy: {
        "/api": {
          target: "http://localhost:8000",
          changeOrigin: true,
        },
      },
    },
  },
  env: {
    schema: {
      PUBLIC_TURNSTILE_SITE_KEY: envField.string({
        context: "client",
        access: "public",
      }),
      PUBLIC_API_BASE_URL: envField.string({
        context: "client",
        access: "public",
        default: "",
      }),
      PUBLIC_S3_ORIGIN: envField.string({
        context: "client",
        access: "public",
        default: "",
      }),
      PUBLIC_TURNSTILE_DISABLED: envField.string({
        context: "client",
        access: "public",
        default: "false",
      }),
    },
  },
  security: {
    csp: {
      directives: cspDirectives,
      scriptDirective: {
        // Cloudflare injects its Web Analytics beacon on proxied HTML.
        resources: [
          "'self'",
          "https://challenges.cloudflare.com",
          "https://static.cloudflareinsights.com",
        ],
      },
    },
  },
});
