# OCR speed matrix — December 2026

Status: **Phase 0 (harness) and Phase 1 (tuning) complete locally. Architecture A
is validated on a laptop; the AWS gate is still pending.**

This document records what was measured, not what was hoped. The numbers come
from the real OCR binary in Docker with cgroup CPU and memory limits. They are
directional Lambda measurements: the final gate must run on AWS.

## Question

The product target is a 20-page Spanish PDF in under ~70 seconds without
changing the recognized text, without leaving the AWS free tier, and without an
external OCR provider. The current Lambda runs one page at a time with two
ONNX Runtime threads.

This phase answers four questions:

1. Where does the time go?
2. Which cheap runtime knobs help, and which only look plausible?
3. Does page-level parallelism beat thread-level parallelism?
4. Is INT8 or the `tiny` model a shortcut that preserves quality?

## Method

- Binary: `imgopt-ocr-runtime`, built from `docker/ocr/Dockerfile` inside
  Amazon Linux 2023.
- Runtime: PP-OCRv6 `small`, 300 DPI, detector limit 960 unless noted.
- Limits: Docker `--cpus` and `--memory` plus `--memory-swap=<memory>` so a
  starved run fails instead of thrashing. Lambda has no swap.
- Repetitions: medians and p95 over 2-3 runs per point. A failed config does not
  abort the matrix.
- Quality: page text compared with the baseline output; CER is normalized text
  edit distance. `confidence` is the product's text-length-weighted mean.
- Host: 11th Gen Intel i5-1135G7, 4 physical cores / 8 logical threads, 8 GB
  RAM, Docker Desktop with 8 visible CPUs. This matters: local page-parallel
  scaling saturates at roughly 2.5x, while a Lambda gets dedicated vCPU credits.

### Fixtures

`scripts/ocr/make_fixtures.py` builds reproducible fixtures from the local,
gitignored corpus:

| Fixture | Pages | Source |
|---|---:|---|
| `boe5.pdf`, `boe10.pdf`, `boe20.pdf` | 5/10/20 | BOE pages 009-028, 300 DPI PNGs |
| `dense20.pdf` | 20 | Quixote 1882 scans, embedded as DCTDecode JPEG |
| `quixote3.pdf` | 3 | Existing Quixote scan PDF |
| `mixed.pdf` | - | Existing mixed text/scan PDF |
| `text-layer.pdf` | 1 | Text-layer E2E fixture |

Pillow is not installed on the Windows host, so the script re-executes itself in
`imgopt-ocr-spike` when needed. JPEG pages are embedded directly with
`/DCTDecode`; Pillow's lossless PDF writer inflated 20 dense pages to 78 MB,
over the 25 MiB product limit. The current `dense20.pdf` is 20.3 MB.

### Harness

```bash
python scripts/ocr/make_fixtures.py --force
python scripts/ocr/bench_matrix.py --list-configs
python scripts/ocr/bench_matrix.py \
  --configs baseline,single,quad --fixture boe20.pdf --repeats 3
```

`scripts/ocr/bench_matrix.py` runs Docker, captures wall time, the CLI stage
timings, the stats JSON, peak RSS, estimated GB-s and text drift against the
`baseline` config. Results go to `.local/bench/<fixture>-<timestamp>/`.

The CLI now exposes the experiment knobs and writes `--stats-out`:

```bash
imgopt-ocr --input doc.pdf --out document.json \
  --models /models --size small --threads 1 --dpi 300 --det-limit 960 \
  --opt-level 3 --allow-spinning false \
  --region-batch 4 --image-batch 1 \
  --pages 1-5 --stats-out stats.json
```

`--pages` is benchmark/preview only: the output document contains the selected
pages and `source.pages` still records the full PDF page count.

## Where the time goes

BOE20 at 2 vCPU / 2 threads, 3 runs:

| Stage | Median | Share |
|---|---:|---:|
| Inspect + route | 0.02 s | <1% |
| Render PDF pages | 6.5 s | 4% |
| Decode PNG to RGB | 1.7 s | 1% |
| OCR (detection + recognition) | 173.5 s | 95% |
| Total wall | 183.2 s | 100% |

Render, PNG decode and routing are not the bottleneck. Optimizing them cannot
deliver the target. OCR is the target.

## Baseline reproduction and host variance

The previous phase measured 149.4 s for the same 20 BOE pages. The new harness
measured 183.2 s (p95 184.7 s) on the same host. The text and confidence are
identical. The old PDF copied out of the Docker volume took 164.9 s in a later
run, with the same OCR output.

Conclusion: absolute local numbers move by 10-25% with host load and thermal
state. The gate must always compare against a baseline measured in the same
session. The relative ordering below was stable across runs.

## Threads versus pages

All on BOE20. Threads are intra-op threads on one page at a time; workers are
independent single-thread containers processing disjoint page ranges.

| Shape | CPU | Wall p50 | OCR p50 | GB-s | Notes |
|---|---:|---:|---:|---:|---|
| 1 thread, sequential | 1 vCPU | 272.2 s | 263.1 s | 470 | `tuned` control at opt-level 1 |
| 2 threads, sequential | 2 vCPU | 183.2 s | 173.5 s | 538 | Current Lambda shape |
| 4 threads, sequential | 4 vCPU | 130.0 s | 120.4 s | 898 | Poor thread scaling |
| 4 page workers, tuned | 4 x 1 vCPU | 79.6 s | - | ~550 | Separate containers |
| 5 page workers, tuned | 5 x 1 vCPU | **70.9 s** | - | ~490 | Separate containers |
| 7 page workers, opt-level 1 | 7 x 1 vCPU | 101.5 s | - | - | Laptop saturated |

Thread scaling is the weak lever: 4 threads only gave 2.18x over one thread,
while the machine has 8 logical threads. Page workers gave 3.8x over the
one-thread shape (272.2 / 70.9) and 2.6x over the current 2-thread Lambda shape
(183.2 / 70.9).

The 70.9 s row is the earlier five-container simulation. The in-process
architecture A implementation measured 68.5 s with five Docker CPUs (see
below), so the simulation was accurate. The corrected Lambda tier mapping is
8,846 MB for 5 vCPU; 7,077 MB is 4 vCPU. The remaining uncertainty is Lambda,
not the local model.

## Runtime tuning

BOE5, 1 vCPU / 1 thread, 2 runs per point. CER is against the untuned baseline.

| Config | Wall p50 | vs baseline | Max RSS | CER | Verdict |
|---|---:|---:|---:|---:|---|
| baseline (opt 1) | 68.1 s | - | 50% | 0 | control |
| opt-level 3 | 51.8 s | **-24%** | 52% | 0 | **keep** |
| spin off | 65.9 s | -3% | 52% | 0 | keep (small, free) |
| opt 3 + spin off | **51.1 s** | **-25%** | 50% | 0 | **keep** |
| opt 3 + region batch 8 | 55.1 s | -19% | 84% | 0.00031 | reject |
| opt 3 + region batch 16 @ 3 GB | 60.6 s | -11% | 83% | 0.00085 | reject |

Region batching is counterproductive here. It is slower than opt-level 3 alone,
raises peak RSS to ~84%, and changes text. At 1,769 MB, batch 16 thrashed and
the second run was OOM-killed. The `oar-ocr` default of 4 recognition crops for
the small model is already the right operating point on this CPU.

### Limits, detector and model

| Config | Fixture | Wall | vs tuned | CER | Confidence | Verdict |
|---|---|---:|---:|---:|---:|---|
| tuned (small, det 960, 300 DPI) | BOE20 | 214.5 s | - | 0 | 0.9927 | baseline |
| det 736 | BOE20 | 197.1 s | -8% | 0.00037 | 0.9930 | optional fast |
| tiny | BOE20 | 63.4 s | -70% | 0.00068 | 0.9828 | fast preset only |
| tuned | Quixote3 | 55.0 s | - | 0 | - | baseline |
| det 736 | Quixote3 | 53.8 s | -2% | 0.00815 | - | reject as default |
| tiny | Quixote3 | 24.6 s | -55% | **0.03117** | - | reject as default |

- 250 and 200 DPI saved 0.7 s and 1.2 s on a 5-page job: render is too small a
  share. Both changed text. Keep 300 DPI.
- Detector 640 was 17% faster but lost 5.8% CER: reject.
- `tiny` is a real 3.5-4.3x lever on clean BOE pages, but loses 3.1% CER on the
  dense 1882 Quixote scan. It remains a user-selectable "fast" preset, not the
  default.
- Detector 736 is a possible middle ground for a fast preset, but its Quixote
  drift (0.8% CER) is too high to change the default detector limit.

## INT8

Dynamic INT8 quantization (`onnxruntime.quantization.quantize_dynamic`,
`QInt8`) shrank the models from 9.9/21.2 MB to 2.6/5.5 MB, but it was a clear
regression on CPU:

| Model | BOE page 1 | Text | Confidence |
|---|---:|---:|---:|
| small, opt 3, spin off | 7.7 s | reference | 0.992 |
| small dynamic INT8 | 27.4 s | shorter output | 0.973 |

Dynamic quantization adds per-inference activation quantization overhead and
the model has many convolution nodes. Static QDQ quantization needs
calibration and, for a speedup on CPU, VNNI-class hardware in the Lambda fleet.
It is not a safe default and was dropped after this measurement. The `tiny`
model is faster and better than dynamic INT8 on this workload.

## Architecture A: in-process measurement

The container projection above was implemented: one renderer thread feeds page
PNGs through a channel to five scoped OS threads, each with its own `OarOcr`
engine and one ORT thread. PDFium stays on the renderer thread. The renderer
overlaps recognition instead of adding a 6-10 s serial stage.

Same runtime image, Docker cgroup limits `--cpus`/`--memory` with no swap,
BOE20, three runs per shape. The first Architecture A run used `--cpus=5` with
7,077 MB; that is not a real Lambda tier. Lambda allocates one vCPU per
1,769 MB, so 7,077 MB is 4 vCPU and 8,846 MB is the 5-vCPU tier. The corrected
matrix:

| Shape | CPU / memory | Wall p50 | Wall p95 | GB-s | Peak RSS | Text |
|---|---|---:|---:|---:|---:|---|
| Baseline, 1 worker, 2 threads, opt 1 | 2 vCPU / 3,008 MB | 157.5 s | 165.0 s | 463 | 32.5% | reference |
| 5 workers, 1 thread, opt 3 + spin off | 4 vCPU / 7,077 MB | 82.4 s | 86.5 s | 569 | 56.8% | identical |
| **5 workers, 1 thread, opt 3 + spin off** | **5 vCPU / 8,846 MB** | **67.7 s** | **68.2 s** | **584** | **45.1%** | **identical** |
| 4 workers, 1 thread, opt 3 + spin off | 4 vCPU / 7,077 MB | 73.0 s | 74.7 s | 504 | 45.3% | identical |

- The 5-vCPU/8,846 MB shape is the only one that meets the 70 s gate: 67.7 s
  p50, 68.2 s p95, 2.33x faster than the same-session baseline, byte-identical
  text across all 12 runs.
- The old 7,077 MB target was measured with five Docker CPUs, not a Lambda
  tier. On the real 4-vCPU tier, five workers take 82.4 s p50: oversubscription
  makes them slower than four workers on the same 4 vCPU (73.0 s p50). The
  production memory is therefore 8,846 MB, not 7,077 MB.
- Peak RSS was 4,085,376 KB (3.90 GiB), 45.1% of 8,846 MB. The 4-vCPU
  five-worker shape peaked at 4,112,772 KB (56.8% of 7,077 MB); it is not
  memory-bound, it is CPU-bound.
- The renderer is a real stage: cumulative render work was 11.3 s with five
  workers, 10.4 s with four, and 9.5 s with one. It overlaps recognition; it is
  not additive wall time.
- A serial-render variant (render all 20 pages, then recognize) measured 73.7 s
  with five workers and 80.1 s with four. Pipelining removed ~5 s.
- These GB-s include model load in the Docker wall (as the Lambda billed
  duration does) and exclude S3, DynamoDB and Lambda init. Add ~10 s of Lambda
  overhead: 8.64 GB x 77.7 s = **~671 GB-s per 20-page job** (p50), ~676 at p95.
- At the 200 jobs/month working assumption: 134,200-135,000 GB-s, ~34% of the
  400,000 always-free allowance; ~39% with a 15% contingency. The free tier is
  not the constraint at this volume; the latency gate is. Capacity is ~596 jobs
  at 100% and ~506 with 15% reserved. The shape costs ~36% more per job than the
  same-session baseline (671 vs 492 GB-s) but remains comfortably free.
- Floci E2E with the AL2023 artifact: 3-page Quixote took 23.7-28.5 s and
  confidence 0.9793 (same as before A); 5-page BOE took 23.2 s (4.6 s/page)
  with five engines, confidence 0.9929, and live progress (40% -> 49% -> 67%
  -> 100%). All runs downloaded the JSON and Markdown artifacts. Cold start
  was ~1 s plus model load. The full 20-page BOE E2E at 8,846 MB/5 vCPU
  succeeded: Lambda OCR stage 66.8 s, ~72.8 s from job creation to success,
  confidence 0.9927, progress 40% -> 82% -> 100%, JSON+Markdown downloaded.
  The 4-page mixed PDF (1 text + 3 OCR) took 23.2 s / confidence 0.9793; the
  20-page dense Quixote PDF (20.3 MiB, 48 MP/page) took 81.7 s / 0.9776.
  Dense double-page scans are heavier than BOE20 and exceed the 70 s BOE20
  target; they remain well inside the 900 s Lambda timeout.

Gate A is met locally at 8,846 MB: 67.7 s p50 / 68.2 s p95 with three runs.
The 7,077 MB shape fails it (82.4 s p50). The AWS run still decides whether
Lambda reproduces the 67.7 s, 45.1% RSS and PDFium stability under concurrency.

## Decisions

1. **Keep opt-level 3 and spin off.** Text is identical on BOE20 and Quixote3;
   the gain is 20-25%. It is now the Lambda default.
2. **Do not batch recognition regions.** Default region batch 4 is faster and
   safer than 8/16/32 on this CPU.
3. **Keep small, 300 DPI and detector 960 as defaults.** Detector 736 and tiny
   become optional fast presets after the quality gate.
4. **Do not ship dynamic INT8.** Revisit only with static QDQ calibration on a
   confirmed VNNI host.
5. **Ship A with five single-thread workers at 8,846 MB (5 vCPU).** A renderer
   thread feeds a channel page queue rather than fixed contiguous chunks, so
   page-cost variance does not leave a long tail. PDFium stays on the renderer;
   one `OarOcr` engine per worker. 7,077 MB is 4 vCPU and measures 82.4 s.
6. **Keep a four-worker / 7,077 MB cost-first fallback.** It measures 73.0 s
   p50 / 74.7 s p95, so it misses the 70 s gate; use it only if the latency
   target is relaxed or AWS forces a lower tier. Four workers at 5,308 MB
   (3 vCPU) is untested and slower by construction.
7. **Do not activate architecture B yet.** A is at the latency gate and roughly
   cost-neutral against the same-session baseline (+1.1% pipeline GB-s); B
   remains the option only if AWS measurement fails.

## Next

- Architecture A is implemented behind `OCR_WORKERS`; the Lambda defaults to 5
  and `OCR_WORKERS=1` is the rollback. See the in-process measurement above.
- Measure in AWS: cold and warm 20-page jobs, 10 consecutive runs, peak RSS,
  `Max Memory Used`, PDFium stability, and 10 concurrent jobs.
- Add mixed `tiny`/`small` detection-recognition experiments only if the
  detector share proves material; current evidence points to recognition.
- Re-run the matrix on ARM64 only after an ARM build of ONNX Runtime and PDFium
  exists; ARM is a price lever, not a proven speed lever for this model.
