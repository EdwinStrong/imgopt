# 0008 — Polling instead of WebSockets

- Status: Accepted
- Date: 2026-11-29

## Context

Jobs take seconds, not minutes. A WebSocket or SSE connection would need a
stateful service, connection management and reconnection logic, and would keep
Lambda or API Gateway connections open.

## Decision

The island polls `GET /api/v1/jobs/{id}` with a recursive `setTimeout` and
delays of 1, 1.5, 2, 3 and 5 s plus jitter. Polling pauses while
`document.hidden` and stops after 15 minutes. `sessionStorage` stores only the
job id so a refresh can resume.

## Consequences

- No persistent connections and no extra infrastructure.
- Worst-case status latency is 5 s; the UI says "processing", not a fake
  percentage.
- Twenty polls per job are within the free tier and are cheap DynamoDB reads.
- The server's `progress` and `stage` fields are advisory; the final state is
  always `succeeded` or `failed`.
