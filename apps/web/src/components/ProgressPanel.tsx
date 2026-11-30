import type { Dictionary } from "../i18n/es";
import { formatBytes, type BytesLocale } from "../lib/format";
import type { Job, Phase } from "../lib/state";

interface Props {
  t: Dictionary;
  lang: BytesLocale;
  phase: Phase;
  job: Job | null;
  uploadProgress: number;
  fileName: string;
  fileSize: number | null;
  onCancel: () => void;
}

function stageLabel(t: Dictionary, job: Job | null): string {
  if (!job || !job.stage || job.status === "pending_upload") {
    return t.progress.queued;
  }
  return t.stages[job.stage as keyof Dictionary["stages"]] ?? t.progress.queued;
}

export default function ProgressPanel({
  t,
  lang,
  phase,
  job,
  uploadProgress,
  fileName,
  fileSize,
  onCancel,
}: Props) {
  const uploading = phase === "uploading";
  const percent = uploading
    ? uploadProgress
    : job?.status === "pending_upload"
      ? 0
      : (job?.progress ?? 0);
  const label = uploading ? t.progress.uploading : stageLabel(t, job);

  return (
    <section aria-labelledby="progress-label" className="rounded-2xl border border-line bg-paper p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 id="progress-label" className="text-lg font-semibold tracking-[-0.02em]">
            {uploading ? t.progress.uploadLabel : t.progress.title}
          </h3>
          {fileName ? (
            <p className="mt-1 break-all text-sm text-muted">
              {fileName}
              {fileSize ? ` · ${formatBytes(fileSize, lang)}` : ""}
            </p>
          ) : null}
        </div>
        <span className="rounded-full bg-accent-soft px-2.5 py-1 text-xs font-semibold text-accent-deep">
          {percent}%
        </span>
      </div>

      <progress
        className="progress-track mt-5"
        max={100}
        value={percent}
        aria-labelledby="progress-label"
      />

      <div className="mt-3 flex items-center justify-between gap-3">
        <p role="status" aria-live="polite" className="text-sm font-medium text-accent-deep">
          {label}
        </p>
        <button type="button" className="btn btn-secondary !min-h-10 !px-4 !py-2 !text-xs" onClick={onCancel}>
          {t.progress.cancel}
        </button>
      </div>

      <p className="mt-4 text-xs leading-5 text-muted">{t.progress.hint}</p>
    </section>
  );
}
