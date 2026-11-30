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
for (const key of ["PUBLIC_TURNSTILE_SITE_KEY", "PUBLIC_API_BASE_URL"]) {
  if (!process.env[key] && rootEnv[key]) {
    process.env[key] = rootEnv[key];
  }
}

const publicApiBaseUrl = process.env.PUBLIC_API_BASE_URL || rootEnv.PUBLIC_API_BASE_URL || "";
const apiOrigin = publicApiBaseUrl ? new URL(publicApiBaseUrl).origin : "";
const connectSources = [
  "'self'",
  "https://challenges.cloudflare.com",
  "https://*.s3.amazonaws.com",
  "https://*.s3.us-east-1.amazonaws.com",
  ...(apiOrigin ? [apiOrigin] : []),
].join(" ");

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
    },
  },
  security: {
    csp: {
      directives: [
        "default-src 'self'",
        "img-src 'self' data: blob:",
        "font-src 'self'",
        `connect-src ${connectSources}`,
        "frame-src https://challenges.cloudflare.com",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "manifest-src 'self'",
        "upgrade-insecure-requests",
      ],
      scriptDirective: {
        resources: ["'self'", "https://challenges.cloudflare.com"],
      },
    },
  },
});
