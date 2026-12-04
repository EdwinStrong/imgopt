# OCR free-tier feasibility — December 2026

Status: **analysis for the measured architecture A shape; no AWS bill exists
yet.** The numbers use the 2026-12-04 local measurements at the real Lambda
tiers plus a conservative Lambda overhead. The final answer needs the expected
monthly OCR volume and the current image-worker usage.

## What is actually always free

AWS changed the Free Tier on 2025-07-15. Accounts created before that date keep
the legacy 12-month offers; accounts created after it get up to $200 in credits
over six months. Separately, some allowances are **always free** on every plan:

| Service | Always-free allowance | Relevance |
|---|---|---|
| Lambda | 1,000,000 requests + 400,000 GB-s per month | The binding constraint |
| DynamoDB | 25 GB storage + 25 provisioned WCU/RCU | Job items are tiny |
| SQS | 1,000,000 requests per month | One message per job |
| CloudFront | 1 TB transfer + 10,000,000 requests per month | Output downloads |
| CloudWatch | 5 GB log ingestion + 5 GB storage + 10 alarms | Keep INFO logs |
| S3 | Credit-based for new accounts; legacy 5 GB for 12 months for old ones | Pennies with a short lifecycle |

The 400,000 GB-s Lambda allowance is shared by **all** functions in the
account, including the image worker and the API, and is shared across x86 and
ARM. It is not per function.

## Per-job model

Measured pipeline times are the in-process December run. The Lambda overhead
covers S3 download/upload, progress writes, bootstrap and cold-start model
loading. It is deliberately conservative.

| Shape | Memory | Pipeline | Lambda overhead | Billed duration | GB-s/job |
|---|---:|---:|---:|---:|---:|
| Same-session 2-thread baseline | 3,008 MB | 157.5 s | +10 s | 167.5 s | **492** |
| Historical 2-thread baseline | 3,008 MB | 149.4 s | +5 s | 154.4 s | **454** |
| Historical 2-thread (phase 0) | 3,008 MB | 183.2 s | +5 s | 188.2 s | **552** |
| **A: 5 workers, 5 vCPU** | **8,846 MB** | **67.7 s** | **+10 s** | **77.7 s** | **671** |
| A: 5 workers, 4 vCPU | 7,077 MB | 82.4 s | +10 s | 92.4 s | **638** |
| A: 4 workers, 4 vCPU | 7,077 MB | 73.0 s | +10 s | 83.0 s | **573** |

The key result: the five-worker 5-vCPU shape costs about **36% more per job**
than the same-session two-thread baseline (671 vs 492 GB-s), because the higher
memory more than offsets the lower wall time. Against the historical 149 s
baseline it is about 48% more expensive. The pipeline-only GB-s (no Lambda
overhead) were 584 for five workers at 8,846 MB, 569 for five workers at
7,077 MB, 504 for four workers at 7,077 MB, and 463 for the baseline.

## Monthly capacity in isolation

Assuming the OCR Lambda is the only consumer of the 400,000 GB-s:

| Shape | GB-s/job | Jobs at 100% | Jobs with 15% reserved for API/image worker |
|---|---:|---:|---:|
| Same-session 2 threads | 492 | 813 | 691 |
| Historical 2 threads | 454 | 881 | 749 |
| **A: 5 workers, 5 vCPU** | **671** | **596** | **506** |
| A: 5 workers, 4 vCPU | 638 | 627 | 533 |
| A: 4 workers, 4 vCPU | 573 | 698 | 593 |

Examples for five workers at 8,846 MB:

| OCR jobs/month | GB-s | Share of Lambda free tier |
|---:|---:|---:|
| 100 | 67,100 | 17% |
| 200 | 134,200 | 34% |
| 300 | 201,300 | 50% |
| 400 | 268,400 | 67% |
| 500 | 335,500 | 84% |
| 600 | 402,600 | 101% (paid) |
| 1,000 | 671,000 | 168% (paid) |

At 1,000 jobs the overage is 271,000 GB-s. On x86 that is
271,000 x $0.0000166667 = **$4.52/month**. The marginal cost is small; the
"free tier" question is really "how much headroom do we want before the first
cent".

## What else consumes the allowance

| Consumer | Estimated GB-s/job | Note |
|---|---:|---|
| API polling, 40 requests/job | 2-8 | 512 MB-1 GB, 0.1-0.2 s per request |
| API upload/download requests | <1 | A few requests |
| Image worker | unknown | **Must be measured**; it shares the same 400,000 GB-s |
| Retries | 1x job per retry | A retry reruns OCR from scratch |
| Cold starts | ~35 per cold job at 7 GB, 5 s | Included in the +8-12 s overhead above |

Polling is cheap: 600 jobs x 40 polls x 0.05 GB-s = 1,200 GB-s, 0.3% of the
allowance. The image worker is the real unknown. If it already consumes
100,000 GB-s/month, the five-worker OCR budget drops to ~535 jobs.

## Non-Lambda costs

At 600 jobs/month, with a 1-7 day object lifecycle:

| Item | Monthly estimate |
|---|---:|
| S3 storage (16 MB input + ~1 MB output, short TTL) | <$0.06 |
| S3 PUT/GET requests | <$0.02 |
| DynamoDB | $0 (25 GB always free) |
| SQS | $0 (1M requests always free) |
| CloudFront (1 TB/10M always free) | $0 |
| CloudWatch Logs (5 GB always free) | $0 |
| Data transfer | $0 within the free allowances |

S3 is the only line that can be non-zero for a new account, and a lifecycle
rule keeps it in cents. If the account still has the legacy 5 GB S3 allowance,
a 7-day lifecycle fits comfortably.

## Risks to the free-tier answer

1. **Volume.** The 5-vCPU shape fits ~596 twenty-page OCR jobs/month at 100%
   and ~506 with 15% reserved. The 4-worker/4-vCPU shape fits ~698/~593, but it
   misses the 70 s gate (73.0 s p50 / 74.7 s p95). Above ~600 jobs the overage
   is only a few dollars, but it is no longer "free".
2. **Image worker.** Its GB-s are unknown and share the allowance. Measure it
   before choosing the OCR budget.
3. **Retries.** A transient failure reruns the whole job. At 3 attempts, one
   bad job can cost 3x. Keep the DLQ and the 3-receive cap; monitor it.
4. **Bursts.** The free tier is monthly, not per hour. A burst of 100 jobs
   consumes ~67,100 GB-s (17%) in a short window. Reserved concurrency and a
   budget alarm are the guardrails.
5. **Cold starts.** At low volume almost every job is cold. The +8-12 s
   overhead covers a 5-6 s model load; at 8.8 GB a 5 s cold start alone is
   ~44 GB-s. If five engines load sequentially and take longer, the per-job
   cost rises.
6. **S3 free tier.** The old 5 GB/20k GET/2k PUT 12-month offer no longer
   applies to accounts created after 2025-07-15. The cost is cents, but it is
   not literally zero.

## Actual AWS usage

CloudWatch, `us-east-1`, period 2026-11-01 to 2026-12-04 (the period includes
the December local deploy):

| Function | Memory | Invocations | Duration sum | GB-s |
|---|---:|---:|---:|---:|
| `imgopt-worker-dev` (image worker) | 3,008 MB | 5 | 10.05 s | **29.5** |
| `imgopt-api-dev` | 512 MB | 250 | 8.63 s | **4.3** |

No OCR function is deployed yet. The image worker is effectively idle in this
period, not a meaningful consumer of the 400,000 GB-s. The free-tier budget for
OCR is therefore close to the full allowance, minus a few dozen GB-s.

## 200 jobs/month scenario

This is the working assumption: 200 twenty-page OCR jobs per month.

| Shape | GB-s/job | 200 jobs | Share of 400,000 | With 15% contingency |
|---|---:|---:|---:|---:|
| **A: 5 workers, 5 vCPU** | **671** | **134,200** | **34%** | **39%** |
| A: 5 workers, 4 vCPU | 638 | 127,600 | 32% | 37% |
| A: 4 workers, 4 vCPU | 573 | 114,600 | 29% | 33% |
| Same-session 2 threads | 492 | 98,400 | 25% | 28% |
| Historical 2 threads | 454 | 90,800 | 23% | 27% |

Add the measured image worker and API usage (~34 GB-s for the whole period,
not per month) and the result does not change at this volume. Even if the image
worker grows to 10,000 jobs/month at 2 s and 3 GB (60,000 GB-s), five-worker OCR
plus the image worker would be ~49% of the allowance.

At 200 jobs/month, the 5-vCPU shape uses ~34-39% of the free tier. The free
tier is not the constraint; AWS latency, RSS and PDFium stability are.

The extreme `dense20.pdf` E2E (20 double-page 48 MP scans, 20.3 MiB) took
81.7 s; with the 10 s overhead it is ~792 GB-s/job, ~40% at 200 jobs (~45% with
the 15% contingency). It is still inside the free tier, but it shows that the
20-page cap alone does not bound latency: page pixel density matters.

## Recommendation

- **At the stated 200 jobs/month:** use five workers at 8,846 MB (5 vCPU). It is
  the only measured shape that meets the 70 s gate (67.7 s p50 / 68.2 s p95)
  and uses ~34-39% of the free tier including contingency. The image worker's
  measured usage is negligible.
- **If expected volume is <=400 twenty-page OCR jobs/month:** five workers use
  <=67% of the allowance (<=77% with the 15% contingency); it is comfortable.
- **At 400-500 jobs/month:** the same shape uses 67-84% (77-97% with the
  contingency). It is tight; keep the budget alarm and reserved concurrency.
  The 4-worker/4-vCPU shape is cheaper (~29% at 200 jobs) but misses the 70 s
  gate at 73.0 s p50 / 74.7 s p95.
- **If expected volume is >500 jobs/month:** the free tier is at or over the
  line for OCR alone. The overage is small (about $4.50 per 1,000 jobs at
  671 GB-s), so decide whether the target is "zero bill" or "under a few
  dollars".
- **In all cases:** add a monthly AWS Budget alarm, reserved concurrency on the
  OCR Lambda, a 1-7 day S3 lifecycle, and a DLQ alert. Measure the first 20 real
  cold/warm OCR jobs in AWS before fixing the production memory tier.

At 200 jobs/month the free-tier question is settled: the 5-vCPU shape fits at
~34-39%. The remaining risk is not cost; it is whether AWS reproduces the local
67.7 s and the per-worker RSS without PDFium instability.
