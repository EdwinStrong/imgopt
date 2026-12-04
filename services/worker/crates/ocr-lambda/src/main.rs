//! OCR Lambda entrypoint.
//!
//! SQS receives S3 `ObjectCreated` events from `ocr/uploads/`. Each record is
//! claimed with a conditional DynamoDB write, the OCR pipeline runs entirely
//! locally, and the JSON/Markdown artifacts are written to `ocr/outputs/`.

mod store;

use std::env;
use std::path::PathBuf;
use std::sync::Arc;

use async_trait::async_trait;
use aws_lambda_events::event::s3::S3Event;
use aws_lambda_events::event::sqs::SqsEvent;
use imgopt_adapters::{ObjectStore, S3ObjectStore};
use imgopt_domain::{Claim, WorkerError};
use imgopt_ocr::{
    LiteparsePdf, ModelPaths, OarOcr, OcrModelSize, OcrPipeline, OcrResult, OcrRuntimeConfig,
};
use imgopt_ocr_domain::job::{OcrJobOutput, OcrJobStage, json_key, markdown_key, parse_upload_key};
use imgopt_ocr_domain::{OcrDocument, OcrError, OcrLimits};
use lambda_runtime::{LambdaEvent, run, service_fn};
use serde::Serialize;
use store::{DynamoOcrJobStore, OcrJobStore, worker_error};
use tracing::{error, info, warn};
use tracing_subscriber::EnvFilter;

/// Progress callback shared with the pipeline. It runs on OCR worker threads.
type ProgressFn<'a> = &'a (dyn Fn(u32, u32) + Send + Sync);

/// The pipeline is behind a trait so handler tests do not need PDFium or the
/// OCR models. `LiveRunner` is the production implementation.
#[async_trait]
trait OcrRunner: Send + Sync {
    async fn run(
        &self,
        filename: &str,
        bytes: &[u8],
        progress: ProgressFn<'_>,
    ) -> Result<OcrResult, OcrError>;
}

struct LiveRunner {
    pipeline: OcrPipeline<LiteparsePdf, OarOcr>,
}

#[async_trait]
impl OcrRunner for LiveRunner {
    async fn run(
        &self,
        filename: &str,
        bytes: &[u8],
        progress: ProgressFn<'_>,
    ) -> Result<OcrResult, OcrError> {
        self.pipeline
            .process_with_progress(filename, bytes, progress)
            .await
    }
}

struct App {
    jobs: Arc<dyn OcrJobStore>,
    uploads: Arc<dyn ObjectStore>,
    outputs: Arc<dyn ObjectStore>,
    runner: Arc<dyn OcrRunner>,
    limits: OcrLimits,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Outcome {
    Done,
    Retry,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct BatchItemFailure {
    item_identifier: String,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct BatchResponse {
    batch_item_failures: Vec<BatchItemFailure>,
}

#[tokio::main]
async fn main() -> Result<(), lambda_runtime::Error> {
    tracing_subscriber::fmt()
        .json()
        .with_env_filter(
            EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info")),
        )
        .init();

    let aws_config = aws_config::load_defaults(aws_config::BehaviorVersion::latest()).await;
    let endpoint = env::var("AWS_ENDPOINT_URL").ok();

    let mut s3_builder = aws_sdk_s3::config::Builder::from(&aws_config);
    let mut dynamo_builder = aws_sdk_dynamodb::config::Builder::from(&aws_config);
    if let Some(endpoint) = endpoint {
        s3_builder = s3_builder.endpoint_url(&endpoint).force_path_style(true);
        dynamo_builder = dynamo_builder.endpoint_url(&endpoint);
    }

    let table = env::var("OCR_JOBS_TABLE").unwrap_or_else(|_| "imgopt-ocr-jobs-dev".to_string());
    let uploads_bucket =
        env::var("UPLOADS_BUCKET").unwrap_or_else(|_| "imgopt-uploads-dev".to_string());
    let outputs_bucket =
        env::var("OUTPUTS_BUCKET").unwrap_or_else(|_| "imgopt-outputs-dev".to_string());

    let jobs = DynamoOcrJobStore::new(
        aws_sdk_dynamodb::Client::from_conf(dynamo_builder.build()),
        table,
    );
    let uploads = S3ObjectStore::new(
        aws_sdk_s3::Client::from_conf(s3_builder.clone().build()),
        uploads_bucket,
    );
    let outputs = S3ObjectStore::new(
        aws_sdk_s3::Client::from_conf(s3_builder.build()),
        outputs_bucket,
    );

    let limits = OcrLimits::default();
    let runner = LiveRunner {
        pipeline: build_pipeline(limits)?,
    };

    let app = Arc::new(App {
        jobs: Arc::new(jobs),
        uploads: Arc::new(uploads),
        outputs: Arc::new(outputs),
        runner: Arc::new(runner),
        limits,
    });

    run(service_fn(move |event: LambdaEvent<SqsEvent>| {
        let app = app.clone();
        async move { handler(app, event).await }
    }))
    .await
}

fn build_pipeline(limits: OcrLimits) -> Result<OcrPipeline<LiteparsePdf, OarOcr>, OcrError> {
    let models_dir = env::var_os("OCR_MODELS_DIR")
        .or_else(|| env::var_os("OAR_HOME"))
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("/var/task/models"));
    let size = env::var("OCR_MODEL_SIZE")
        .ok()
        .and_then(|value| OcrModelSize::parse(&value))
        .unwrap_or(OcrModelSize::Small);
    let requested_workers = env_usize("OCR_WORKERS", 5);
    let requested_threads = env::var("OCR_THREADS")
        .ok()
        .and_then(|value| value.parse::<usize>().ok());
    let (workers, threads) = worker_settings(requested_workers, requested_threads);
    let det_limit = env_usize("OCR_DET_LIMIT", 960) as u32;
    let dpi = env_usize("OCR_DPI", 300) as u32;
    let optimization_level = env_usize("OCR_OPT_LEVEL", 3);
    if optimization_level > 3 {
        return Err(OcrError::Ocr {
            message: "OCR_OPT_LEVEL must be between 0 and 3".to_string(),
        });
    }
    let allow_spinning = env_bool("OCR_ALLOW_SPINNING", false);

    let config = OcrRuntimeConfig {
        threads,
        det_limit,
        optimization_level: optimization_level as u8,
        allow_spinning: Some(allow_spinning),
        ..OcrRuntimeConfig::default()
    };
    let models = ModelPaths::in_dir(&models_dir, size);
    let mut engines = Vec::with_capacity(workers);
    for _ in 0..workers {
        engines.push(OarOcr::new(models.clone(), config)?);
    }
    let pipeline =
        OcrPipeline::from_workers(LiteparsePdf::new(), engines, limits)?.with_dpi(dpi)?;
    info!(
        models = %models_dir.display(),
        size = size.as_str(),
        workers,
        threads,
        det_limit,
        dpi,
        optimization_level,
        allow_spinning,
        "ocr pipeline configured"
    );
    Ok(pipeline)
}

/// Resolve the worker count and intra-op threads. Parallel workers default to
/// one thread each; the one-worker rollback keeps the original two threads.
fn worker_settings(workers: usize, threads: Option<usize>) -> (usize, usize) {
    let workers = workers.clamp(1, 16);
    let threads = threads.unwrap_or(if workers > 1 { 1 } else { 2 }).max(1);
    (workers, threads)
}

fn env_bool(name: &str, default: bool) -> bool {
    env::var(name)
        .ok()
        .and_then(|value| match value.to_ascii_lowercase().as_str() {
            "1" | "true" | "yes" => Some(true),
            "0" | "false" | "no" => Some(false),
            _ => None,
        })
        .unwrap_or(default)
}

fn job_ref(id: uuid::Uuid) -> String {
    // The job UUID is the download credential; logs keep only a correlation prefix.
    id.to_string()[..8].to_string()
}

async fn handler(
    app: Arc<App>,
    event: LambdaEvent<SqsEvent>,
) -> Result<BatchResponse, lambda_runtime::Error> {
    let mut failures = Vec::new();

    for record in event.payload.records {
        let receive_count = record
            .attributes
            .get("ApproximateReceiveCount")
            .and_then(|value| value.parse::<u32>().ok())
            .unwrap_or(1);
        let item_identifier = record
            .message_id
            .clone()
            .unwrap_or_else(|| "unknown".to_string());

        match process_record(&app, record.body.as_deref(), receive_count).await {
            Ok(Outcome::Done) => {}
            Ok(Outcome::Retry) => failures.push(BatchItemFailure { item_identifier }),
            Err(error) => {
                error!(code = %error.code, retryable = error.retryable, "sqs record failed");
                if error.retryable {
                    failures.push(BatchItemFailure { item_identifier });
                }
            }
        }
    }

    Ok(BatchResponse {
        batch_item_failures: failures,
    })
}

async fn process_record(
    app: &App,
    body: Option<&str>,
    receive_count: u32,
) -> Result<Outcome, WorkerError> {
    let body = body
        .ok_or_else(|| WorkerError::permanent("invalid_sqs_body", "The SQS record has no body."))?;
    let event: S3Event = serde_json::from_str(body).map_err(|error| {
        WorkerError::permanent("invalid_s3_event", format!("Invalid S3 event: {error}"))
    })?;

    for record in event.records {
        let key =
            record
                .s3
                .object
                .url_decoded_key
                .clone()
                .or_else(|| {
                    record.s3.object.key.as_deref().and_then(|value| {
                        urlencoding::decode(value).ok().map(|key| key.into_owned())
                    })
                })
                .unwrap_or_default();

        let Some(job_id) = parse_upload_key(&key) else {
            info!(key = %key, "ignoring unrelated S3 key");
            continue;
        };

        if process_job(app, job_id, receive_count).await? == Outcome::Retry {
            return Ok(Outcome::Retry);
        }
    }

    Ok(Outcome::Done)
}

async fn process_job(
    app: &App,
    job_id: uuid::Uuid,
    receive_count: u32,
) -> Result<Outcome, WorkerError> {
    let Some(job) = app.jobs.load(job_id).await? else {
        info!(job_ref = %job_ref(job_id), "ocr job not found; skipping");
        return Ok(Outcome::Done);
    };

    if job.status.is_finished() {
        info!(job_ref = %job_ref(job_id), status = %job.status, "ocr job already finished; skipping");
        return Ok(Outcome::Done);
    }

    if app.jobs.claim(job_id, receive_count).await? == Claim::Skip {
        info!(job_ref = %job_ref(job_id), "ocr job claim skipped; duplicate delivery");
        return Ok(Outcome::Done);
    }

    let result = run_pipeline(app, job_id, &job.source).await;
    match result {
        Ok(()) => Ok(Outcome::Done),
        Err(error) if error.retryable => {
            if receive_count >= 3 {
                error!(job_ref = %job_ref(job_id), code = %error.code, "ocr retries exhausted; failing job");
                app.jobs.fail(job_id, &error.code, &error.message).await?;
            } else {
                app.jobs.release(job_id).await?;
            }
            Ok(Outcome::Retry)
        }
        Err(error) => {
            error!(job_ref = %job_ref(job_id), code = %error.code, "permanent OCR failure");
            app.jobs.fail(job_id, &error.code, &error.message).await?;
            Ok(Outcome::Done)
        }
    }
}

async fn run_pipeline(
    app: &App,
    job_id: uuid::Uuid,
    source: &imgopt_ocr_domain::job::OcrJobSource,
) -> Result<(), WorkerError> {
    app.jobs
        .progress(job_id, OcrJobStage::Downloading, 5)
        .await?;
    info!(job_ref = %job_ref(job_id), "ocr stage start");
    let bytes = app.uploads.get(&source.key).await?;
    app.limits
        .validate_bytes(bytes.len())
        .map_err(worker_error)?;

    app.jobs
        .progress(job_id, OcrJobStage::Validating, 15)
        .await?;
    app.jobs
        .progress(job_id, OcrJobStage::Rendering, 25)
        .await?;
    app.jobs
        .progress(job_id, OcrJobStage::Recognizing, 40)
        .await?;

    // Page progress is produced on blocking OCR threads; this task owns the
    // DynamoDB writes and keeps the percentage monotonic.
    let (progress_tx, mut progress_rx) = tokio::sync::mpsc::unbounded_channel::<(u32, u32)>();
    let progress_jobs = app.jobs.clone();
    let progress_task = tokio::spawn(async move {
        let mut last = 40_u8;
        while let Some((done, total)) = progress_rx.recv().await {
            if total == 0 {
                continue;
            }
            let ratio = u64::from(done.min(total)) * 45 / u64::from(total);
            let value = (40 + ratio as u8).clamp(40, 85);
            if value <= last {
                continue;
            }
            last = value;
            if let Err(error) = progress_jobs
                .progress(job_id, OcrJobStage::Recognizing, value)
                .await
            {
                warn!(%job_id, %error, "ocr page progress update failed");
            }
        }
    });
    let result = app
        .runner
        .run(&source.filename, &bytes, &|done, total| {
            let _ = progress_tx.send((done, total));
        })
        .await;
    drop(progress_tx);
    let _ = progress_task.await;
    let result = result.map_err(worker_error)?;

    let json = serde_json::to_vec_pretty(&result.document).map_err(|error| {
        WorkerError::permanent(
            "serialize_failed",
            format!("Serialize OCR document: {error}"),
        )
    })?;
    let markdown = result.document.markdown.as_bytes().to_vec();

    app.jobs
        .progress(job_id, OcrJobStage::Uploading, 85)
        .await?;
    let json_key = json_key(job_id);
    let markdown_key = markdown_key(job_id);
    app.outputs
        .put(
            &json_key,
            json.clone(),
            "application/json; charset=utf-8",
            Some(&attachment(&source.filename, "json")),
        )
        .await?;
    app.outputs
        .put(
            &markdown_key,
            markdown.clone(),
            "text/markdown; charset=utf-8",
            Some(&attachment(&source.filename, "md")),
        )
        .await?;

    app.jobs
        .progress(job_id, OcrJobStage::Finalizing, 95)
        .await?;
    let output = OcrJobOutput {
        json_key,
        markdown_key,
        json_bytes: json.len() as u64,
        markdown_bytes: markdown.len() as u64,
        pages: result.document.pages.len() as u32,
        text_pages: result.stats.text_pages,
        ocr_pages: result.stats.ocr_pages,
        confidence: document_confidence(&result.document),
        duration_ms: result.stats.total_ms,
    };
    app.jobs.succeed(job_id, &output).await?;
    info!(
        job_ref = %job_ref(job_id),
        pages = output.pages,
        text_pages = output.text_pages,
        ocr_pages = output.ocr_pages,
        duration_ms = output.duration_ms,
        "ocr job succeeded"
    );
    Ok(())
}

fn document_confidence(document: &OcrDocument) -> Option<f32> {
    let mut weighted = 0.0_f32;
    let mut weight = 0_u64;
    for page in &document.pages {
        let Some(confidence) = page.confidence else {
            continue;
        };
        let characters = page.text.chars().count().max(1) as u64;
        weighted += confidence * characters as f32;
        weight += characters;
    }
    if weight == 0 {
        return None;
    }
    let mean = weighted / weight as f32;
    mean.is_finite().then_some(mean.clamp(0.0, 1.0))
}

fn attachment(source_filename: &str, extension: &str) -> String {
    let stem = source_filename
        .rsplit_once('.')
        .map(|(stem, _)| stem)
        .unwrap_or(source_filename);
    let mut safe = String::with_capacity(stem.len());
    for character in stem.chars() {
        if character.is_ascii_alphanumeric() || matches!(character, '.' | '-' | '_') {
            safe.push(character);
        } else {
            safe.push('-');
        }
    }
    let safe = safe.trim_matches(['.', '-', '_']);
    let stem = if safe.is_empty() {
        "document"
    } else {
        &safe[..safe.len().min(80)]
    };
    format!("attachment; filename=\"{stem}.{extension}\"")
}

fn env_usize(name: &str, default: usize) -> usize {
    env::var(name)
        .ok()
        .and_then(|value| value.parse().ok())
        .unwrap_or(default)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;
    use std::sync::Mutex;

    use imgopt_domain::WorkerError;
    use imgopt_ocr::OcrStats;
    use imgopt_ocr_domain::job::{OcrJobOutput, OcrJobSnapshot, OcrJobSource, OcrJobStatus};
    use imgopt_ocr_domain::{OcrContentType, OcrDocument, OcrPage, OcrSource};
    use uuid::Uuid;

    struct FakeJobs {
        job: Mutex<Option<OcrJobSnapshot>>,
        skip_claim: bool,
        released: Mutex<bool>,
        failed: Mutex<Option<(String, String)>>,
        output: Mutex<Option<OcrJobOutput>>,
        stages: Mutex<Vec<OcrJobStage>>,
        progress_values: Mutex<Vec<(OcrJobStage, u8)>>,
    }

    impl FakeJobs {
        fn pending(id: Uuid) -> Self {
            Self {
                job: Mutex::new(Some(OcrJobSnapshot {
                    id,
                    status: OcrJobStatus::PendingUpload,
                    source: OcrJobSource {
                        key: format!("ocr/uploads/{id}/original"),
                        filename: "boe.pdf".to_string(),
                        content_type: OcrContentType::Pdf,
                        bytes: 10,
                    },
                    attempts: 0,
                })),
                skip_claim: false,
                released: Mutex::new(false),
                failed: Mutex::new(None),
                output: Mutex::new(None),
                stages: Mutex::new(Vec::new()),
                progress_values: Mutex::new(Vec::new()),
            }
        }

        fn with_status(self, status: OcrJobStatus) -> Self {
            if let Some(job) = self.job.lock().expect("job").as_mut() {
                job.status = status;
            }
            self
        }

        fn skip_claim(mut self) -> Self {
            self.skip_claim = true;
            self
        }
    }

    #[async_trait]
    impl OcrJobStore for FakeJobs {
        async fn load(&self, _id: Uuid) -> Result<Option<OcrJobSnapshot>, WorkerError> {
            Ok(self.job.lock().expect("job").clone())
        }

        async fn claim(&self, _id: Uuid, _attempts: u32) -> Result<Claim, WorkerError> {
            Ok(if self.skip_claim {
                Claim::Skip
            } else {
                Claim::Claimed
            })
        }

        async fn progress(
            &self,
            _id: Uuid,
            stage: OcrJobStage,
            progress: u8,
        ) -> Result<(), WorkerError> {
            self.stages.lock().expect("stages").push(stage);
            self.progress_values
                .lock()
                .expect("progress values")
                .push((stage, progress));
            Ok(())
        }

        async fn succeed(&self, _id: Uuid, output: &OcrJobOutput) -> Result<(), WorkerError> {
            *self.output.lock().expect("output") = Some(output.clone());
            Ok(())
        }

        async fn fail(&self, _id: Uuid, code: &str, message: &str) -> Result<(), WorkerError> {
            *self.failed.lock().expect("failed") = Some((code.to_string(), message.to_string()));
            Ok(())
        }

        async fn release(&self, _id: Uuid) -> Result<(), WorkerError> {
            *self.released.lock().expect("released") = true;
            Ok(())
        }
    }

    #[derive(Default)]
    struct FakeObjects {
        objects: Mutex<HashMap<String, Vec<u8>>>,
    }

    impl FakeObjects {
        fn with(key: &str, bytes: Vec<u8>) -> Self {
            Self {
                objects: Mutex::new(HashMap::from([(key.to_string(), bytes)])),
            }
        }

        fn keys(&self) -> Vec<String> {
            self.objects
                .lock()
                .expect("objects")
                .keys()
                .cloned()
                .collect()
        }

        fn get(&self, key: &str) -> Option<Vec<u8>> {
            self.objects.lock().expect("objects").get(key).cloned()
        }
    }

    #[async_trait]
    impl ObjectStore for FakeObjects {
        async fn get(&self, key: &str) -> Result<Vec<u8>, WorkerError> {
            self.objects
                .lock()
                .expect("objects")
                .get(key)
                .cloned()
                .ok_or_else(|| WorkerError::retryable("s3_get_failed", "object not found"))
        }

        async fn put(
            &self,
            key: &str,
            body: Vec<u8>,
            _content_type: &str,
            _content_disposition: Option<&str>,
        ) -> Result<(), WorkerError> {
            self.objects
                .lock()
                .expect("objects")
                .insert(key.to_string(), body);
            Ok(())
        }
    }

    enum FakeOutcome {
        Ok(Box<OcrResult>),
        Unsupported,
        Io,
    }

    struct FakeRunner {
        result: FakeOutcome,
        calls: Mutex<u32>,
        progress_pages: u32,
    }

    impl FakeRunner {
        fn ok() -> Self {
            let document = OcrDocument::new(
                OcrSource::new("boe.pdf", OcrContentType::Pdf, 10, 1, Some(300)),
                vec![OcrPage::ocr(
                    1,
                    "Constitución Española".to_string(),
                    Some(0.95),
                    100,
                    200,
                )],
            );
            Self {
                result: FakeOutcome::Ok(Box::new(OcrResult {
                    document,
                    stats: OcrStats {
                        total_ms: 42,
                        text_layer_ms: 0,
                        render_ms: 10,
                        ocr_ms: 30,
                        text_pages: 0,
                        ocr_pages: 1,
                        ..Default::default()
                    },
                })),
                calls: Mutex::new(0),
                progress_pages: 0,
            }
        }

        fn ok_with_pages(progress_pages: u32) -> Self {
            let mut runner = Self::ok();
            runner.progress_pages = progress_pages;
            runner
        }

        fn unsupported() -> Self {
            Self {
                result: FakeOutcome::Unsupported,
                calls: Mutex::new(0),
                progress_pages: 0,
            }
        }

        fn io_error() -> Self {
            Self {
                result: FakeOutcome::Io,
                calls: Mutex::new(0),
                progress_pages: 0,
            }
        }
    }

    #[async_trait]
    impl OcrRunner for FakeRunner {
        async fn run(
            &self,
            _filename: &str,
            _bytes: &[u8],
            progress: &(dyn Fn(u32, u32) + Send + Sync),
        ) -> Result<OcrResult, OcrError> {
            *self.calls.lock().expect("calls") += 1;
            for done in 1..=self.progress_pages {
                progress(done, self.progress_pages);
            }
            match &self.result {
                FakeOutcome::Ok(result) => Ok(result.as_ref().clone()),
                FakeOutcome::Unsupported => Err(OcrError::UnsupportedType),
                FakeOutcome::Io => Err(OcrError::io("disk")),
            }
        }
    }

    fn app(jobs: Arc<FakeJobs>, objects: Arc<FakeObjects>, runner: Arc<FakeRunner>) -> App {
        App {
            jobs,
            uploads: objects.clone(),
            outputs: objects,
            runner,
            limits: OcrLimits::default(),
        }
    }

    fn event_body(key: &str) -> String {
        serde_json::json!({
            "Records": [{
                "eventVersion": "2.0",
                "eventSource": "aws:s3",
                "awsRegion": "us-east-1",
                "eventTime": "2026-12-02T00:00:00.000Z",
                "eventName": "ObjectCreated:Put",
                "userIdentity": { "principalId": "EXAMPLE" },
                "requestParameters": { "sourceIPAddress": "127.0.0.1" },
                "responseElements": {
                    "x-amz-request-id": "request",
                    "x-amz-id-2": "request-2"
                },
                "s3": {
                    "s3SchemaVersion": "1.0",
                    "configurationId": "test",
                    "bucket": {
                        "name": "uploads",
                        "ownerIdentity": { "principalId": "EXAMPLE" },
                        "arn": "arn:aws:s3:::uploads"
                    },
                    "object": {
                        "key": key,
                        "size": 10,
                        "versionId": "version",
                        "eTag": "etag",
                        "sequencer": "sequencer"
                    }
                }
            }]
        })
        .to_string()
    }

    #[tokio::test]
    async fn success_writes_json_markdown_and_marks_the_job() {
        let id = Uuid::new_v4();
        let key = format!("ocr/uploads/{id}/original");
        let jobs = Arc::new(FakeJobs::pending(id));
        let objects = Arc::new(FakeObjects::with(&key, b"%PDF-1.7".to_vec()));
        let runner = Arc::new(FakeRunner::ok());

        let outcome = process_record(
            &app(jobs.clone(), objects.clone(), runner),
            Some(&event_body(&key)),
            1,
        )
        .await
        .expect("record");

        assert_eq!(outcome, Outcome::Done);
        let keys = objects.keys();
        assert!(keys.contains(&format!("outputs/ocr/{id}/document.json")));
        assert!(keys.contains(&format!("outputs/ocr/{id}/document.md")));
        let json = objects
            .get(&format!("outputs/ocr/{id}/document.json"))
            .expect("json artifact");
        let value: serde_json::Value = serde_json::from_slice(&json).expect("valid json");
        assert_eq!(value["schema_version"], "1");
        assert_eq!(value["pages"][0]["route"], "ocr");

        let output = jobs.output.lock().expect("output").clone().expect("output");
        assert_eq!(output.pages, 1);
        assert_eq!(output.ocr_pages, 1);
        assert_eq!(output.json_bytes, json.len() as u64);
        assert!(output.confidence.expect("confidence") > 0.9);
        assert!(jobs.failed.lock().expect("failed").is_none());
    }

    #[tokio::test]
    async fn page_progress_is_published_while_recognizing() {
        let id = Uuid::new_v4();
        let key = format!("ocr/uploads/{id}/original");
        let jobs = Arc::new(FakeJobs::pending(id));
        let objects = Arc::new(FakeObjects::with(&key, b"%PDF-1.7".to_vec()));
        let runner = Arc::new(FakeRunner::ok_with_pages(4));

        let outcome = process_record(
            &app(jobs.clone(), objects, runner),
            Some(&event_body(&key)),
            1,
        )
        .await
        .expect("record");

        assert_eq!(outcome, Outcome::Done);
        let updates = jobs.progress_values.lock().expect("progress").clone();
        let recognizing: Vec<u8> = updates
            .iter()
            .filter(|(stage, _)| *stage == OcrJobStage::Recognizing)
            .map(|(_, progress)| *progress)
            .collect();
        assert!(recognizing.contains(&40), "stage start is reported");
        assert!(
            recognizing
                .iter()
                .any(|progress| (41..=84).contains(progress)),
            "page progress advances between 40 and 85: {recognizing:?}"
        );
        assert_eq!(recognizing.last(), Some(&85));
    }

    #[test]
    fn worker_settings_use_one_thread_per_parallel_worker() {
        assert_eq!(worker_settings(5, None), (5, 1));
        assert_eq!(worker_settings(4, None), (4, 1));
        assert_eq!(worker_settings(1, None), (1, 2));
        assert_eq!(worker_settings(5, Some(2)), (5, 2));
        assert_eq!(worker_settings(0, Some(0)), (1, 1));
        assert_eq!(worker_settings(99, None), (16, 1));
    }

    #[tokio::test]
    async fn finished_jobs_are_skipped_without_work() {
        let id = Uuid::new_v4();
        let jobs = Arc::new(FakeJobs::pending(id).with_status(OcrJobStatus::Succeeded));
        let objects = Arc::new(FakeObjects::default());
        let runner = Arc::new(FakeRunner::ok());

        let outcome = process_record(
            &app(jobs, objects.clone(), runner.clone()),
            Some(&event_body(&format!("ocr/uploads/{id}/original"))),
            1,
        )
        .await
        .expect("record");

        assert_eq!(outcome, Outcome::Done);
        assert!(objects.keys().is_empty());
        assert_eq!(*runner.calls.lock().expect("calls"), 0);
    }

    #[tokio::test]
    async fn duplicate_deliveries_are_skipped() {
        let id = Uuid::new_v4();
        let jobs = Arc::new(FakeJobs::pending(id).skip_claim());
        let objects = Arc::new(FakeObjects::default());
        let runner = Arc::new(FakeRunner::ok());

        let outcome = process_record(
            &app(jobs, objects.clone(), runner),
            Some(&event_body(&format!("ocr/uploads/{id}/original"))),
            1,
        )
        .await
        .expect("record");

        assert_eq!(outcome, Outcome::Done);
        assert!(objects.keys().is_empty());
    }

    #[tokio::test]
    async fn permanent_errors_fail_the_job_once() {
        let id = Uuid::new_v4();
        let key = format!("ocr/uploads/{id}/original");
        let jobs = Arc::new(FakeJobs::pending(id));
        let objects = Arc::new(FakeObjects::with(&key, b"not a pdf".to_vec()));
        let runner = Arc::new(FakeRunner::unsupported());

        let outcome = process_record(
            &app(jobs.clone(), objects, runner),
            Some(&event_body(&key)),
            1,
        )
        .await
        .expect("record");

        assert_eq!(outcome, Outcome::Done);
        let failed = jobs.failed.lock().expect("failed").clone().expect("failed");
        assert_eq!(failed.0, "unsupported_type");
    }

    #[tokio::test]
    async fn retryable_errors_release_then_fail_on_the_third_attempt() {
        let id = Uuid::new_v4();
        let key = format!("ocr/uploads/{id}/original");

        let jobs = Arc::new(FakeJobs::pending(id));
        let objects = Arc::new(FakeObjects::with(&key, b"%PDF-1.7".to_vec()));
        let runner = Arc::new(FakeRunner::io_error());
        let outcome = process_record(
            &app(jobs.clone(), objects.clone(), runner),
            Some(&event_body(&key)),
            1,
        )
        .await
        .expect("record");
        assert_eq!(outcome, Outcome::Retry);
        assert!(*jobs.released.lock().expect("released"));
        assert!(jobs.failed.lock().expect("failed").is_none());

        let jobs = Arc::new(FakeJobs::pending(id));
        let objects = Arc::new(FakeObjects::with(&key, b"%PDF-1.7".to_vec()));
        let runner = Arc::new(FakeRunner::io_error());
        let outcome = process_record(
            &app(jobs.clone(), objects, runner),
            Some(&event_body(&key)),
            3,
        )
        .await
        .expect("record");
        assert_eq!(outcome, Outcome::Retry);
        assert!(jobs.failed.lock().expect("failed").is_some());
    }

    #[tokio::test]
    async fn unrelated_keys_and_invalid_bodies_are_handled() {
        let jobs = Arc::new(FakeJobs::pending(Uuid::new_v4()));
        let objects = Arc::new(FakeObjects::default());
        let runner = Arc::new(FakeRunner::ok());
        let app = app(jobs, objects, runner);

        let outcome = process_record(
            &app,
            Some(&event_body("uploads/not-an-ocr-key/original")),
            1,
        )
        .await
        .expect("record");
        assert_eq!(outcome, Outcome::Done);

        let error = process_record(&app, Some("not json"), 1)
            .await
            .expect_err("invalid body");
        assert_eq!(error.code, "invalid_s3_event");
    }

    #[test]
    fn attachments_are_ascii_safe() {
        assert_eq!(
            attachment("../../mi documento.pdf", "md"),
            "attachment; filename=\"mi-documento.md\""
        );
        assert_eq!(
            attachment("", "json"),
            "attachment; filename=\"document.json\""
        );
    }

    #[test]
    fn confidence_is_weighted_by_text_length() {
        let document = OcrDocument::new(
            OcrSource::new("x.pdf", OcrContentType::Pdf, 1, 2, Some(300)),
            vec![
                OcrPage::ocr(1, "aaaa".to_string(), Some(0.5), 1, 1),
                OcrPage::ocr(2, "b".to_string(), Some(1.0), 1, 1),
            ],
        );
        let confidence = document_confidence(&document).expect("confidence");
        assert!((confidence - 0.6).abs() < 1e-6);
    }
}
