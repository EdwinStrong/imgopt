import { PUBLIC_TURNSTILE_DISABLED, PUBLIC_TURNSTILE_SITE_KEY } from "astro:env/client";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type SubmitEvent,
} from "react";

import { getDictionary, type Lang } from "../i18n";
import type { Dictionary } from "../i18n/es";
import { api, ApiProblemError } from "../lib/api";
import type { components } from "../lib/api-types";
import { formatBytes, formatConfidence } from "../lib/format";
import {
  clearJobSession,
  hasStoredJobSession,
  readJobSession,
  storeJobSession,
  type JobSession,
} from "../lib/job-session";
import { loadTurnstile } from "../lib/turnstile";
import { sha256Hex, uploadWithProgress, UploadError } from "../lib/upload";

type OcrConfig = components["schemas"]["OcrConfigResponse"];
type OcrJob = components["schemas"]["OcrJobSchema"];
type OcrArtifact = components["schemas"]["OcrArtifactSchema"];

const DEFAULT_ACCEPTED = ["application/pdf", "image/png", "image/jpeg"];
const DEFAULT_MAX_BYTES = 25 * 1024 * 1024;
const TURNSTILE_DISABLED = PUBLIC_TURNSTILE_DISABLED === "true";
const LOCAL_TURNSTILE_TOKEN = "local-development-token";
const JOB_KEY = "imgopt.ocr.jobId";
const ARTIFACT_ORDER = ["markdown", "json"];

type Phase = "idle" | "requesting" | "uploading" | "processing" | "succeeded" | "failed";

interface Props {
  lang: Lang;
}

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function messageForError(error: unknown, t: Dictionary): string {
  if (error instanceof ApiProblemError) {
    switch (error.code) {
      case "rate_limited":
        return t.ocr.uploader.errors.rate;
      case "captcha_failed":
        return t.ocr.uploader.errors.captcha;
      case "captcha_unavailable":
        return t.ocr.uploader.errors.unavailable;
      case "upload_too_large":
        return t.ocr.uploader.errors.size;
      case "unsupported_content_type":
        return t.ocr.uploader.errors.type;
      case "job_not_found":
      case "job_token_invalid":
        return t.ocr.uploader.errors.expired;
      default:
        return t.ocr.uploader.errors.server;
    }
  }
  if (error instanceof UploadError) {
    if (error.message === "subtle_crypto_unavailable") return t.uploader.errors.hash;
    if (error.message === "network_error" || error.message === "timeout") {
      return t.ocr.uploader.errors.network;
    }
    return t.ocr.uploader.errors.server;
  }
  if (error instanceof TypeError) return t.ocr.uploader.errors.network;
  return t.ocr.uploader.errors.unknown;
}

function stageLabel(job: OcrJob | null, t: Dictionary): string {
  if (!job?.stage) return t.ocr.progress.uploadLabel;
  return t.ocr.stages[job.stage] ?? t.ocr.progress.title;
}

export default function OcrApp({ lang }: Props) {
  const t = getDictionary(lang);
  const [config, setConfig] = useState<OcrConfig | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [job, setJob] = useState<OcrJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [token, setToken] = useState<string | null>(null);
  const [turnstileError, setTurnstileError] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [textError, setTextError] = useState(false);
  const [copied, setCopied] = useState(false);
  const [resuming, setResuming] = useState(false);

  const controllerRef = useRef<AbortController | null>(null);
  const sessionRef = useRef<JobSession | null>(null);
  const widgetHostRef = useRef<HTMLDivElement | null>(null);
  const widgetIdRef = useRef<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const errorRef = useRef<HTMLDivElement | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  const accepted = (config?.limits.acceptedContentTypes ?? DEFAULT_ACCEPTED) as readonly string[];
  const maxBytes = config?.limits.maxUploadBytes ?? DEFAULT_MAX_BYTES;
  const busy = phase === "requesting" || phase === "uploading" || phase === "processing";
  const verificationPending = Boolean(file) && !TURNSTILE_DISABLED && !token && !turnstileError;

  useEffect(() => {
    const controller = new AbortController();
    api
      .GET("/api/v1/ocr/config", { signal: controller.signal })
      .then(({ data }) => {
        if (data) setConfig(data);
      })
      .catch(() => {
        // The defaults are safe; the server remains the authority.
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (error) errorRef.current?.focus();
  }, [error]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  const loadText = useCallback(async (session: JobSession, controller: AbortController) => {
    setText(null);
    setTextError(false);
    try {
      const { data } = await api.GET("/api/v1/ocr/jobs/{job_id}/text", {
        params: { path: { job_id: session.jobId } },
        headers: { "X-Imgopt-Job-Token": session.accessToken },
        signal: controller.signal,
      });
      if (data) setText(data.text);
      else setTextError(true);
    } catch (caught) {
      if (!isAbort(caught)) setTextError(true);
    }
  }, []);

  useEffect(() => {
    if (TURNSTILE_DISABLED) {
      setToken(LOCAL_TURNSTILE_TOKEN);
      setTurnstileError(false);
      return;
    }
    if (!file) return;
    const host = widgetHostRef.current;
    if (!host) return;

    let cancelled = false;
    loadTurnstile()
      .then(() => {
        if (cancelled || !window.turnstile || !widgetHostRef.current) return;
        if (widgetIdRef.current) window.turnstile.remove(widgetIdRef.current);
        widgetIdRef.current = window.turnstile.render(widgetHostRef.current, {
          sitekey: PUBLIC_TURNSTILE_SITE_KEY,
          action: "imgopt-upload",
          theme: "light",
          size: "flexible",
          appearance: "interaction-only",
          language: lang,
          callback: (value) => setToken(value),
          "expired-callback": () => setToken(null),
          "error-callback": () => {
            setToken(null);
            setTurnstileError(true);
          },
        });
      })
      .catch(() => {
        if (!cancelled) {
          setToken(null);
          setTurnstileError(true);
        }
      });

    return () => {
      cancelled = true;
      if (widgetIdRef.current && window.turnstile) {
        window.turnstile.remove(widgetIdRef.current);
        widgetIdRef.current = null;
      }
    };
  }, [file, lang]);

  const resetWidget = useCallback(() => {
    setToken(TURNSTILE_DISABLED ? LOCAL_TURNSTILE_TOKEN : null);
    if (widgetIdRef.current && window.turnstile) {
      window.turnstile.reset(widgetIdRef.current);
    }
  }, []);

  function selectFile(selected: File) {
    if (!accepted.includes(selected.type)) {
      setError(t.ocr.uploader.errors.type);
      return;
    }
    if (selected.size <= 0) {
      setError(t.ocr.uploader.errors.empty);
      return;
    }
    if (selected.size > maxBytes) {
      setError(t.ocr.uploader.errors.size);
      return;
    }
    setError(null);
    setToken(TURNSTILE_DISABLED ? LOCAL_TURNSTILE_TOKEN : null);
    setTurnstileError(false);
    setFile(selected);
    setJob(null);
    setPhase("idle");
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (selected) selectFile(selected);
  }

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    if (busy) return;
    const selected = event.dataTransfer.files?.[0];
    if (selected) selectFile(selected);
  }

  function reset() {
    controllerRef.current?.abort();
    controllerRef.current = null;
    sessionRef.current = null;
    resetWidget();
    clearJobSession(JOB_KEY);
    setFile(null);
    setJob(null);
    setError(null);
    setPhase("idle");
    setUploadProgress(0);
    setText(null);
    setTextError(false);
    setCopied(false);
    setResuming(false);
    if (inputRef.current) inputRef.current.value = "";
  }

  async function pollJob(session: JobSession, controller: AbortController): Promise<OcrJob | null> {
    for (let attempt = 0; attempt < 300; attempt += 1) {
      if (controller.signal.aborted) return null;
      const { data, error: problem } = await api.GET("/api/v1/ocr/jobs/{job_id}", {
        params: { path: { job_id: session.jobId } },
        headers: { "X-Imgopt-Job-Token": session.accessToken },
        signal: controller.signal,
      });
      if (!data) {
        throw new ApiProblemError((problem as { code?: string } | undefined)?.code ?? null);
      }
      setJob(data);
      setResuming(false);
      if (data.status === "succeeded") {
        setPhase("succeeded");
        void loadText(session, controller);
        return data;
      }
      if (data.status === "failed" || data.status === "expired") {
        sessionRef.current = null;
        clearJobSession(JOB_KEY);
        setPhase("failed");
        return data;
      }
      setPhase("processing");
      await new Promise((resolve) => setTimeout(resolve, 2000));
    }
    throw new Error("timeout");
  }

  useEffect(() => {
    const session = readJobSession(JOB_KEY);
    if (!session) {
      if (hasStoredJobSession(JOB_KEY)) {
        setError(t.ocr.uploader.errors.expired);
        setPhase("failed");
      }
      clearJobSession(JOB_KEY);
      return;
    }
    sessionRef.current = session;
    const controller = new AbortController();
    controllerRef.current = controller;
    setResuming(true);
    setPhase("processing");
    (async () => {
      try {
        await pollJob(session, controller);
      } catch (caught) {
        if (isAbort(caught)) return;
        sessionRef.current = null;
        clearJobSession(JOB_KEY);
        setError(messageForError(caught, t));
        setPhase("failed");
      }
    })();
    return () => controller.abort();
    // t is stable for the page language; resume once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function copyText() {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError(t.ocr.results.copyError);
    }
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setError(t.ocr.uploader.errors.empty);
      return;
    }
    if (!token) {
      setError(t.ocr.uploader.errors.captcha);
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;
    setError(null);
    setPhase("requesting");

    try {
      const body = {
        filename: file.name,
        contentType: file.type || "application/octet-stream",
        bytes: file.size,
      };
      const bodyHash = await sha256Hex(JSON.stringify(body));
      const { data, error: problem } = await api.POST("/api/v1/ocr/uploads", {
        body,
        headers: {
          "CF-Turnstile-Response": token,
          "x-amz-content-sha256": bodyHash,
        },
        signal: controller.signal,
      });
      if (!data) {
        throw new ApiProblemError((problem as { code?: string } | undefined)?.code ?? null);
      }
      const session = { jobId: data.jobId, accessToken: data.accessToken };
      storeJobSession(JOB_KEY, session);
      sessionRef.current = session;

      setPhase("uploading");
      await uploadWithProgress({
        url: data.upload.url,
        fields: data.upload.fields ?? {},
        file,
        onProgress: setUploadProgress,
        signal: controller.signal,
      });

      setPhase("processing");
      await pollJob(session, controller);
    } catch (caught) {
      if (isAbort(caught)) return;
      sessionRef.current = null;
      clearJobSession(JOB_KEY);
      resetWidget();
      setError(messageForError(caught, t));
      setPhase("failed");
    }
  }

  async function download(artifact: OcrArtifact) {
    const session = sessionRef.current;
    if (!job || !session) {
      setError(t.ocr.uploader.errors.download);
      return;
    }
    setDownloading(artifact.id);
    try {
      const { data } = await api.GET("/api/v1/ocr/jobs/{job_id}/download/{artifact}", {
        params: { path: { job_id: session.jobId, artifact: artifact.id } },
        headers: { "X-Imgopt-Job-Token": session.accessToken },
      });
      if (!data) {
        setError(t.ocr.uploader.errors.download);
        return;
      }
      window.location.assign(data.url);
    } catch {
      setError(t.ocr.uploader.errors.download);
    } finally {
      setDownloading(null);
    }
  }

  const progress = job?.progress ?? (phase === "uploading" ? uploadProgress : 0);
  const artifactForMetrics = job?.artifacts.find((artifact) => artifact.id === "markdown");
  const confidence = artifactForMetrics?.confidence ?? job?.artifacts[0]?.confidence ?? null;
  const artifacts = job
    ? [...job.artifacts].sort(
        (a, b) => ARTIFACT_ORDER.indexOf(a.id) - ARTIFACT_ORDER.indexOf(b.id),
      )
    : [];

  return (
    <div>
      {error ? (
        <div
          ref={errorRef}
          role="alert"
          tabIndex={-1}
          className="mb-4 rounded-xl border border-danger/25 bg-danger-soft px-4 py-3 text-sm leading-6 text-danger"
        >
          {error}
        </div>
      ) : null}

      {phase === "succeeded" && job ? (
        <section
          aria-labelledby="ocr-results-title"
          className="card rise p-6 sm:p-7"
        >
          <p className="eyebrow">{t.ocr.results.eyebrow}</p>

          <div className="mt-3 grid gap-8 lg:grid-cols-[minmax(0,1fr)_19rem]">
            <div className="min-w-0">
              <h2 id="ocr-results-title" className="text-3xl">
                {t.ocr.results.title}
              </h2>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
                {t.ocr.results.subtitle}
              </p>

              <div className="mt-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h3 id="ocr-text-title" className="text-sm font-semibold text-ink">
                    {t.ocr.results.textTitle}
                  </h3>
                  <button
                    type="button"
                    className="btn btn-secondary !min-h-9 !px-3 !py-1.5 !text-xs"
                    onClick={() => void copyText()}
                    disabled={text === null}
                  >
                    {copied ? t.ocr.results.copied : t.ocr.results.copy}
                  </button>
                </div>
                <p className="sr-only" role="status">
                  {copied ? t.ocr.results.copied : ""}
                </p>
                {textError ? (
                  <p className="mt-3 rounded-xl bg-danger-soft px-3 py-2 text-sm leading-6 text-danger">
                    {t.ocr.results.textError}
                  </p>
                ) : text === null ? (
                  <p
                    className="mt-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm text-muted"
                    role="status"
                  >
                    {t.ocr.results.textLoading}
                  </p>
                ) : (
                  <pre
                    className="md-sample mt-3 max-h-[28rem] min-h-64 overflow-y-auto"
                    tabIndex={0}
                  >
                    {text}
                  </pre>
                )}
              </div>
            </div>

            <aside className="flex flex-col gap-4">
              <dl className="grid grid-cols-2 gap-3 text-sm lg:grid-cols-1">
                <div className="rounded-xl border border-line bg-surface px-4 py-3">
                  <dt className="text-xs text-muted">{t.ocr.results.pagesLabel}</dt>
                  <dd className="mt-1 text-lg font-semibold">
                    {artifactForMetrics?.pages ?? job.artifacts[0]?.pages ?? 0}
                  </dd>
                </div>
                <div className="rounded-xl border border-line bg-surface px-4 py-3">
                  <dt className="text-xs text-muted">{t.ocr.results.confidenceLabel}</dt>
                  <dd className="mt-1 text-lg font-semibold">
                    {confidence === null ? (
                      <>
                        <span aria-hidden="true">—</span>
                        <span className="sr-only">{t.ocr.results.confidenceNotApplicable}</span>
                      </>
                    ) : (
                      formatConfidence(confidence)
                    )}
                  </dd>
                </div>
              </dl>

              <div className="grid gap-2">
                {artifacts.map((artifact) => (
                  <button
                    key={artifact.id}
                    type="button"
                    className="btn btn-secondary w-full !flex-col !gap-0.5"
                    onClick={() => void download(artifact)}
                    disabled={downloading !== null}
                  >
                    <span>
                      {downloading === artifact.id
                        ? t.ocr.results.downloading
                        : t.ocr.results.download.replace(
                            "{{name}}",
                            artifact.id === "markdown"
                              ? t.ocr.results.markdown
                              : t.ocr.results.json,
                          )}
                    </span>
                    <span className="text-xs font-normal text-muted">
                      {formatBytes(artifact.bytes, lang)}
                    </span>
                  </button>
                ))}
              </div>

              <p className="text-xs leading-5 text-muted">{t.ocr.results.expires}</p>
              <button type="button" className="btn btn-primary w-full" onClick={reset}>
                {t.ocr.results.again}
              </button>
            </aside>
          </div>
        </section>
      ) : phase === "failed" ? (
        <section className="rounded-2xl border border-danger/25 bg-danger-soft p-5">
          <h3 className="text-lg font-semibold tracking-[-0.02em] text-danger">
            {t.ocr.results.failedTitle}
          </h3>
          <p className="mt-2 text-sm leading-6 text-danger/90">{t.ocr.results.failedBody}</p>
          <button type="button" className="btn btn-primary mt-4 w-full" onClick={reset}>
            {t.ocr.results.retry}
          </button>
        </section>
      ) : busy ? (
        <section className="card p-6">
          <p className="eyebrow">{t.ocr.progress.title}</p>
          <p className="mt-3 text-sm font-medium text-ink" aria-live="polite">
            {resuming && !job ? t.ocr.progress.resuming : stageLabel(job, t)}
          </p>
          <div
            className="mt-3 h-2 overflow-hidden rounded-full bg-line"
            role="progressbar"
            aria-label={t.ocr.progress.title}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
          >
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-500"
              style={{ width: `${Math.max(5, Math.min(progress, 100))}%` }}
            />
          </div>
          <p className="mt-2 text-xs text-muted">{progress}%</p>
          <p className="mt-4 text-sm leading-6 text-muted">{t.ocr.progress.hint}</p>
          <button type="button" className="btn btn-secondary mt-4 w-full" onClick={reset}>
            {t.ocr.progress.cancel}
          </button>
        </section>
      ) : (
        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          <div>
            <label
              htmlFor="ocr-file"
              className="dropzone lg:min-h-44"
              data-dragging={dragging ? "true" : "false"}
              data-disabled={busy ? "true" : "false"}
              onDragOver={(event) => {
                event.preventDefault();
                if (!busy) setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
            >
              <input
                ref={inputRef}
                id="ocr-file"
                name="document"
                type="file"
                accept={accepted.join(",")}
                className="visually-hidden"
                onChange={onFileChange}
                disabled={busy}
                aria-describedby="ocr-file-hint"
              />
              <span className="flex flex-col items-center">
                <span className="grid h-14 w-14 place-items-center rounded-2xl border border-line bg-surface shadow-sm">
                  <svg aria-hidden="true" viewBox="0 0 24 24" className="h-6 w-6" fill="none">
                    <path
                      d="M7 3.5h7l4 4V20a1.5 1.5 0 01-1.5 1.5h-9A1.5 1.5 0 016 20V5a1.5 1.5 0 011-1.5z"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeLinejoin="round"
                    />
                    <path d="M14 3.5V8h4.5" stroke="currentColor" strokeWidth="1.5" />
                    <path
                      d="M9 13h6M9 17h4"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                    />
                  </svg>
                </span>
                {file ? (
                  <span className="mt-4 min-w-0 text-center">
                    <span className="block break-all text-sm font-semibold text-ink">
                      {file.name}
                    </span>
                    <span className="mt-0.5 block text-xs text-muted">
                      {formatBytes(file.size, lang)}
                    </span>
                  </span>
                ) : (
                  <span className="mt-4 text-center">
                    <span className="block text-base font-semibold text-ink">
                      {t.ocr.uploader.choose}
                    </span>
                    <span className="mt-1 block text-sm text-muted">{t.ocr.uploader.drop}</span>
                  </span>
                )}
              </span>
            </label>
            <p id="ocr-file-hint" className="field-hint mt-2">
              {t.ocr.uploader.hint}
            </p>
          </div>

          {file ? (
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs text-muted">{t.ocr.uploader.change}</span>
              <button
                type="button"
                className="btn btn-secondary !min-h-10 !px-4 !py-2 !text-xs"
                onClick={reset}
              >
                {t.ocr.uploader.remove}
              </button>
            </div>
          ) : null}

          <div
            ref={widgetHostRef}
            className={
              file && !TURNSTILE_DISABLED ? "overflow-hidden rounded-xl" : "hidden"
            }
          />

          {turnstileError ? (
            <p className="rounded-xl bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
              {t.ocr.uploader.turnstileError}
            </p>
          ) : null}

          <button
            type="submit"
            className="btn btn-primary w-full"
            disabled={!file || busy || Boolean(turnstileError) || verificationPending}
          >
            {verificationPending ? t.ocr.uploader.verifying : t.ocr.uploader.submit}
          </button>
          <p className="text-center text-xs text-muted">{t.ocr.uploader.secure}</p>
        </form>
      )}
    </div>
  );
}
