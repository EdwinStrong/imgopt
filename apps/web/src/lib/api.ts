import { PUBLIC_API_BASE_URL } from "astro:env/client";
import createClient from "openapi-fetch";

import type { paths } from "./api-types";

export const api = createClient<paths>({
  baseUrl: PUBLIC_API_BASE_URL || "",
});

export interface Problem {
  code?: string;
  detail?: string;
  status?: number;
  retryAfter?: number;
  title?: string;
}

export class ApiProblemError extends Error {
  readonly code: string | null;

  constructor(code: string | null) {
    super(code ?? "api_error");
    this.name = "ApiProblemError";
    this.code = code;
  }
}

export function asProblem(error: unknown): Problem | null {
  if (error && typeof error === "object") {
    return error as Problem;
  }
  return null;
}
