import { useEffect, useState } from "react";

import type { Dictionary } from "../i18n/es";
import { api } from "../lib/api";
import { formatBytes, savingsLabel, type BytesLocale } from "../lib/format";
import type { Job } from "../lib/state";

interface Props {
  t: Dictionary;
  lang: BytesLocale;
  job: Job;
  beforeUrl: string | null;
  accessToken: string | null;
  downloading: string | null;
  onDownload: (variant: string) => void;
  onReset: () => void;
}

function variantLabel(t: Dictionary, id: string, fallback: string): string {
  return t.variants[id as keyof Dictionary["variants"]] ?? fallback;
}

export default function ResultCard({
  t,
  lang,
  job,
  beforeUrl,
  accessToken,
  downloading,
  onDownload,
  onReset,
}: Props) {
  const dimensions =
    job.source.width && job.source.height
      ? `${job.source.width} × ${job.source.height} px`
      : null;

  const best =
    job.variants.find((variant) => variant.id === "avif") ??
    job.variants.find((variant) => variant.id === "optimized") ??
    null;
  const bestId = best?.id ?? null;
  const bestLabel = best ? variantLabel(t, best.id, best.label) : null;
  const [afterUrl, setAfterUrl] = useState<string | null>(null);
  const [position, setPosition] = useState(50);

  useEffect(() => {
    if (!accessToken || !bestId || !beforeUrl) return;
    let cancelled = false;
    api
      .GET("/api/v1/jobs/{job_id}/download/{variant}", {
        params: { path: { job_id: job.id, variant: bestId } },
        headers: { "X-Imgopt-Job-Token": accessToken },
      })
      .then(({ data }) => {
        if (!cancelled && data) setAfterUrl(data.url);
      })
      .catch(() => {
        // The variants still download without an inline preview.
      });
    return () => {
      cancelled = true;
    };
  }, [accessToken, beforeUrl, bestId, job.id]);

  const width = job.source.width || 3;
  const height = job.source.height || 2;
  const showComparison = Boolean(beforeUrl && afterUrl);

  return (
    <section
      aria-labelledby="results-title"
      className="rounded-2xl border border-line bg-paper p-5"
    >
      <p className="eyebrow">{t.results.eyebrow}</p>
      <h3 id="results-title" className="mt-1 text-2xl font-bold tracking-[-0.035em]">
        {t.results.title}
      </h3>
      <p className="mt-1.5 text-sm leading-6 text-muted">{t.results.subtitle}</p>

      <div className="mt-4 flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded-xl border border-line bg-surface px-3 py-2.5 text-sm">
        <span className="max-w-full break-all font-medium">{job.source.filename}</span>
        <span className="text-muted">{formatBytes(job.source.bytes, lang)}</span>
        {dimensions ? <span className="text-muted">{dimensions}</span> : null}
      </div>

      {best ? (
        <div className="mt-4 flex flex-wrap items-end justify-between gap-4 rounded-xl border border-accent/20 bg-accent-soft/70 px-4 py-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.12em] text-accent-deep">
              {bestLabel} · {t.results.fullSize}
            </p>
            <p className="mt-1 text-sm text-muted">
              {t.results.source} {formatBytes(job.source.bytes, lang)} → {bestLabel}{" "}
              {formatBytes(best.bytes, lang)}
            </p>
          </div>
          <p className="font-display text-4xl leading-none text-accent-deep sm:text-5xl">
            {savingsLabel(t.results.savings, best.savingsPct)}
          </p>
        </div>
      ) : null}

      {showComparison && bestLabel ? (
        <figure className="mt-4">
          <div
            className="compare mx-auto"
            style={{
              aspectRatio: `${width} / ${height}`,
              maxWidth: `calc(32rem * ${width / height})`,
            }}
          >
            <img
              src={beforeUrl ?? undefined}
              alt={t.results.compareOriginalAlt}
              className="compare-img"
              draggable={false}
            />
            <img
              src={afterUrl ?? undefined}
              alt={t.results.compareOptimizedAlt}
              className="compare-img"
              style={{ clipPath: `inset(0 0 0 ${position}%)` }}
              draggable={false}
            />

            <span className="compare-tag compare-tag-start">{t.results.source}</span>
            <span className="compare-tag compare-tag-end">{bestLabel}</span>

            <span
              className="compare-line"
              style={{ left: `${position}%` }}
              aria-hidden="true"
            />
            <span
              className="compare-handle"
              style={{ left: `${position}%` }}
              aria-hidden="true"
            >
              <svg
                viewBox="0 0 24 24"
                className="h-4 w-4"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M8 8 4 12l4 4M16 8l4 4-4 4" />
              </svg>
            </span>

            <input
              type="range"
              min={0}
              max={100}
              step={1}
              value={position}
              onChange={(event) => setPosition(Number(event.currentTarget.value))}
              className="compare-range"
              aria-label={t.results.compareLabel}
            />
          </div>
        </figure>
      ) : null}

      {job.variants.length ? (
        <ul className="mt-4 space-y-2.5">
          {job.variants.map((variant) => (
            <li
              key={variant.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-3"
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-md bg-ink px-1.5 py-0.5 text-[0.65rem] font-bold uppercase tracking-wide text-surface">
                    {variant.format}
                  </span>
                  <span className="text-sm font-semibold">
                    {variantLabel(t, variant.id, variant.label)}
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted">
                  {variant.width} × {variant.height} px · {formatBytes(variant.bytes, lang)}
                  {variant.savingsPct > 0
                    ? ` · ${savingsLabel(t.results.savings, variant.savingsPct)}`
                    : ""}
                </p>
              </div>
              <button
                type="button"
                className="btn btn-secondary !min-h-11 !px-4 !py-2 !text-sm"
                onClick={() => onDownload(variant.id)}
                disabled={downloading === variant.id}
              >
                {downloading === variant.id ? "…" : t.results.download}
                <span className="visually-hidden">
                  {" "}
                  {variantLabel(t, variant.id, variant.label)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      <p className="mt-4 text-xs leading-5 text-muted">{t.results.expires}</p>

      <button type="button" className="btn btn-primary mt-4 w-full" onClick={onReset}>
        {t.results.again}
      </button>
    </section>
  );
}
