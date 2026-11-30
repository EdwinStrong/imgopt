import type { Dictionary } from "../i18n/es";
import { formatBytes, savingsLabel, type BytesLocale } from "../lib/format";
import type { Job } from "../lib/state";

interface Props {
  t: Dictionary;
  lang: BytesLocale;
  job: Job;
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
  downloading,
  onDownload,
  onReset,
}: Props) {
  const dimensions =
    job.source.width && job.source.height
      ? `${job.source.width} × ${job.source.height} px`
      : null;

  return (
    <section aria-labelledby="results-title" className="rounded-2xl border border-line bg-paper p-5">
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
