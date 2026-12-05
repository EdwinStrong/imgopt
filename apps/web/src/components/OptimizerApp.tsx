import { PUBLIC_TURNSTILE_DISABLED, PUBLIC_TURNSTILE_SITE_KEY } from "astro:env/client";
import {
  useCallback,
  useEffect,
  useReducer,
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
import { formatBytes } from "../lib/format";
import {
  clearJobSession,
  hasStoredJobSession,
  readJobSession,
  storeJobSession,
  type JobSession,
} from "../lib/job-session";
import { JobGoneError, pollJob } from "../lib/poll";
import { initialState, isBusy, reducer } from "../lib/state";
import { loadTurnstile } from "../lib/turnstile";
import { sha256Hex, uploadWithProgress, UploadError } from "../lib/upload";
import ProgressPanel from "./ProgressPanel";
import ResultCard from "./ResultCard";

type ConfigResponse = components["schemas"]["ConfigResponse"];

const JOB_KEY = "imgopt.jobId";
const DEFAULT_ACCEPTED = ["image/jpeg", "image/png", "image/webp", "image/avif"];
const DEFAULT_MAX_BYTES = 25 * 1024 * 1024;
const TURNSTILE_DISABLED = PUBLIC_TURNSTILE_DISABLED === "true";
const LOCAL_TURNSTILE_TOKEN = "local-development-token";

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
        return t.uploader.errors.rate;
      case "captcha_failed":
        return t.uploader.errors.captcha;
      case "captcha_unavailable":
        return t.uploader.errors.unavailable;
      case "upload_too_large":
        return t.uploader.errors.size;
      case "unsupported_content_type":
        return t.uploader.errors.type;
      case "job_not_found":
      case "job_token_invalid":
        return t.uploader.errors.expired;
      default:
        return t.uploader.errors.server;
    }
  }
  if (error instanceof UploadError) {
    if (error.message === "subtle_crypto_unavailable") return t.uploader.errors.hash;
    if (error.message === "network_error" || error.message === "timeout") {
      return t.uploader.errors.network;
    }
    return t.uploader.errors.server;
  }
  if (error instanceof TypeError) return t.uploader.errors.network;
  return t.uploader.errors.unknown;
}

export default function OptimizerApp({ lang }: Props) {
  const t = getDictionary(lang);
  const [state, dispatch] = useReducer(reducer, initialState);
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [turnstileError, setTurnstileError] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);
  const sessionRef = useRef<JobSession | null>(null);
  const widgetHostRef = useRef<HTMLDivElement | null>(null);
  const widgetIdRef = useRef<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const errorRef = useRef<HTMLDivElement | null>(null);

  const accepted = (config?.limits.acceptedContentTypes ?? DEFAULT_ACCEPTED) as readonly string[];
  const maxBytes = config?.limits.maxUploadBytes ?? DEFAULT_MAX_BYTES;
  const busy = isBusy(state);
  // Turnstile solves in the background; submitting before it hands back a token
  // used to surface a captcha error with no widget left to retry.
  const verificationPending =
    Boolean(state.file) && !TURNSTILE_DISABLED && !token && !turnstileError;

  useEffect(() => {
    const controller = new AbortController();
    api
      .GET("/api/v1/config", { signal: controller.signal })
      .then(({ data }) => {
        if (data) setConfig(data);
      })
      .catch(() => {
        // The defaults are safe; the server remains the authority.
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const url = state.previewUrl;
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [state.previewUrl]);

  useEffect(() => {
    if (state.error) errorRef.current?.focus();
  }, [state.error]);

  useEffect(() => {
    if (state.phase === "succeeded") {
      clearJobSession(JOB_KEY);
    } else if (state.phase === "failed") {
      clearJobSession(JOB_KEY);
      sessionRef.current = null;
      setAccessToken(null);
    }
  }, [state.phase]);

  useEffect(() => {
    if (TURNSTILE_DISABLED) {
      setToken(LOCAL_TURNSTILE_TOKEN);
      setTurnstileError(false);
      return;
    }
    if (!state.file) return;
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
  }, [state.file, lang]);

  const resetWidget = useCallback(() => {
    setToken(TURNSTILE_DISABLED ? LOCAL_TURNSTILE_TOKEN : null);
    if (widgetIdRef.current && window.turnstile) {
      window.turnstile.reset(widgetIdRef.current);
    }
  }, []);

  const startPolling = useCallback(
    async (session: JobSession) => {
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;

      try {
        await pollJob(
          session,
          (job) => dispatch({ type: "job_updated", job }),
          controller.signal,
        );
      } catch (error) {
        if (isAbort(error)) return;
        sessionRef.current = null;
        setAccessToken(null);
        clearJobSession(JOB_KEY);
        if (error instanceof JobGoneError) {
          dispatch({ type: "job_gone", message: t.uploader.errors.expired });
          return;
        }
        dispatch({ type: "error", message: t.uploader.errors.unknown });
      }
    },
    [t],
  );

  useEffect(() => {
    const session = readJobSession(JOB_KEY);
    if (!session) {
      if (hasStoredJobSession(JOB_KEY)) {
        dispatch({ type: "job_gone", message: t.uploader.errors.expired });
      }
      clearJobSession(JOB_KEY);
      return;
    }
    sessionRef.current = session;
    setAccessToken(session.accessToken);
    dispatch({ type: "resume", jobId: session.jobId });
    void startPolling(session);
    return () => controllerRef.current?.abort();
  }, [startPolling]);

  function selectFile(file: File) {
    if (!accepted.includes(file.type)) {
      dispatch({ type: "file_error", message: t.uploader.errors.type });
      return;
    }
    if (file.size <= 0) {
      dispatch({ type: "file_error", message: t.uploader.errors.empty });
      return;
    }
    if (file.size > maxBytes) {
      dispatch({ type: "file_error", message: t.uploader.errors.size });
      return;
    }

    setToken(TURNSTILE_DISABLED ? LOCAL_TURNSTILE_TOKEN : null);
    setTurnstileError(false);
    dispatch({
      type: "file_selected",
      file,
      previewUrl: URL.createObjectURL(file),
    });
  }

  function clearFile() {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setAccessToken(null);
    if (inputRef.current) inputRef.current.value = "";
    dispatch({ type: "reset" });
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (file) selectFile(file);
  }

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    if (busy) return;
    const file = event.dataTransfer.files?.[0];
    if (file) selectFile(file);
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!state.file) {
      dispatch({ type: "error", message: t.uploader.errors.empty });
      return;
    }
    if (!token) {
      dispatch({ type: "error", message: t.uploader.errors.captcha });
      return;
    }

    const controller = new AbortController();
    controllerRef.current = controller;
    dispatch({ type: "ticket_requested" });

    try {
      const body = {
        filename: state.file.name,
        contentType: state.file.type || "application/octet-stream",
        bytes: state.file.size,
        tool: "optimize",
      };
      const bodyHash = await sha256Hex(JSON.stringify(body));

      const { data, error } = await api.POST("/api/v1/uploads", {
        body,
        headers: {
          "CF-Turnstile-Response": token,
          "x-amz-content-sha256": bodyHash,
        },
        signal: controller.signal,
      });

      if (!data) {
        const problem = error as { code?: string } | undefined;
        throw new ApiProblemError(problem?.code ?? null);
      }

      const session = { jobId: data.jobId, accessToken: data.accessToken };
      dispatch({ type: "ticket_received", jobId: data.jobId });
      storeJobSession(JOB_KEY, session);
      sessionRef.current = session;
      setAccessToken(session.accessToken);

      await uploadWithProgress({
        url: data.upload.url,
        fields: data.upload.fields ?? {},
        file: state.file,
        onProgress: (percent) => dispatch({ type: "upload_progress", percent }),
        signal: controller.signal,
      });

      dispatch({ type: "upload_complete" });
      await startPolling(session);
    } catch (error) {
      if (isAbort(error)) return;
      resetWidget();
      dispatch({ type: "error", message: messageForError(error, t) });
    }
  }

  async function handleDownload(variant: string) {
    if (!state.jobId) return;
    const session = sessionRef.current;
    if (!session) {
      dispatch({ type: "download_error", message: t.uploader.errors.download });
      return;
    }
    setDownloading(variant);
    try {
      const { data } = await api.GET("/api/v1/jobs/{job_id}/download/{variant}", {
        params: { path: { job_id: session.jobId, variant } },
        headers: { "X-Imgopt-Job-Token": session.accessToken },
      });
      if (!data) {
        dispatch({ type: "download_error", message: t.uploader.errors.download });
        return;
      }
      window.location.assign(data.url);
    } catch {
      dispatch({ type: "download_error", message: t.uploader.errors.download });
    } finally {
      setDownloading(null);
    }
  }

  function reset() {
    controllerRef.current?.abort();
    controllerRef.current = null;
    sessionRef.current = null;
    setAccessToken(null);
    resetWidget();
    clearJobSession(JOB_KEY);
    dispatch({ type: "reset" });
  }

  const showProgress =
    state.phase === "requesting_ticket" ||
    state.phase === "uploading" ||
    state.phase === "processing";

  return (
    <div>
      {state.error ? (
        <div
          ref={errorRef}
          role="alert"
          tabIndex={-1}
          className="mb-4 rounded-xl border border-danger/25 bg-danger-soft px-4 py-3 text-sm leading-6 text-danger"
        >
          {state.error}
        </div>
      ) : null}

      {state.phase === "succeeded" && state.job ? (
        <ResultCard
          t={t}
          lang={lang}
          job={state.job}
          beforeUrl={state.previewUrl}
          accessToken={accessToken}
          downloading={downloading}
          onDownload={handleDownload}
          onReset={reset}
        />
      ) : state.phase === "failed" ? (
        <section
          aria-labelledby="failure-title"
          className="rounded-2xl border border-danger/25 bg-danger-soft p-5"
        >
          <h3 id="failure-title" className="text-lg font-semibold tracking-[-0.02em] text-danger">
            {t.results.failedTitle}
          </h3>
          <p className="mt-2 text-sm leading-6 text-danger/90">{t.results.failedBody}</p>
          <button type="button" className="btn btn-primary mt-4 w-full" onClick={reset}>
            {t.results.retry}
          </button>
        </section>
      ) : showProgress ? (
        <ProgressPanel
          t={t}
          lang={lang}
          phase={state.phase}
          job={state.job}
          uploadProgress={state.uploadProgress}
          fileName={state.file?.name ?? state.job?.source.filename ?? ""}
          fileSize={state.file?.size ?? state.job?.source.bytes ?? null}
          onCancel={reset}
        />
      ) : (
        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          <div>
            <label
              htmlFor="image-file"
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
                id="image-file"
                name="image"
                type="file"
                accept={accepted.join(",")}
                className="visually-hidden"
                onChange={onFileChange}
                disabled={busy}
                aria-describedby="file-hint"
              />

              {state.file && state.previewUrl ? (
                <span className="flex min-w-0 flex-col items-center gap-3">
                  <img
                    src={state.previewUrl}
                    alt={t.uploader.previewAlt}
                    className="max-h-40 max-w-full rounded-xl border border-line bg-surface object-contain"
                  />
                  <span className="min-w-0">
                    <span className="block break-all text-sm font-semibold text-ink">
                      {state.file.name}
                    </span>
                    <span className="mt-0.5 block text-xs text-muted">
                      {formatBytes(state.file.size, lang)}
                    </span>
                  </span>
                </span>
              ) : (
                <span className="flex flex-col items-center">
                  <span className="grid h-14 w-14 place-items-center rounded-2xl border border-line bg-surface shadow-sm">
                    <svg aria-hidden="true" viewBox="0 0 24 24" className="h-6 w-6" fill="none">
                      <path
                        d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5"
                        stroke="currentColor"
                        strokeWidth="1.6"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                      <path
                        d="M4 15.5v2A2.5 2.5 0 006.5 20h11a2.5 2.5 0 002.5-2.5v-2"
                        stroke="currentColor"
                        strokeWidth="1.6"
                        strokeLinecap="round"
                      />
                    </svg>
                  </span>
                  <span className="mt-4 text-base font-semibold text-ink">{t.uploader.choose}</span>
                  <span className="mt-1 text-sm text-muted">{t.uploader.drop}</span>
                </span>
              )}
            </label>
            <p id="file-hint" className="field-hint mt-2">
              {t.uploader.hint}
            </p>
          </div>

          {state.file ? (
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs text-muted">{t.uploader.change}</span>
              <button
                type="button"
                className="btn btn-secondary !min-h-10 !px-4 !py-2 !text-xs"
                onClick={clearFile}
              >
                {t.uploader.remove}
              </button>
            </div>
          ) : null}

          <div
            ref={widgetHostRef}
            className={
              state.file && !TURNSTILE_DISABLED ? "overflow-hidden rounded-xl" : "hidden"
            }
          />

          {turnstileError ? (
            <p className="rounded-xl bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
              {t.uploader.turnstileError}
            </p>
          ) : null}

          <button
            type="submit"
            className="btn btn-primary w-full"
            disabled={!state.file || busy || Boolean(turnstileError) || verificationPending}
          >
            {verificationPending ? t.uploader.verifying : t.uploader.submit}
          </button>
        </form>
      )}
    </div>
  );
}
