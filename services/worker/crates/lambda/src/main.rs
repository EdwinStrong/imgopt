use std::env;
use std::sync::Arc;

use aws_lambda_events::event::s3::S3Event;
use aws_lambda_events::event::sqs::SqsEvent;
use imgopt_adapters::{DynamoJobStore, JobStore, ObjectStore, S3ObjectStore};
use imgopt_domain::{
    Claim, ContentType, JobStage, JobStatus, Limits, OutputVariant, WorkerError, download_filename,
    output_key, parse_upload_key,
};
use lambda_runtime::{LambdaEvent, run, service_fn};
use serde::Serialize;
use tracing::{error, info};
use tracing_subscriber::EnvFilter;

#[derive(Clone)]
struct App {
    jobs: Arc<dyn JobStore>,
    uploads: Arc<dyn ObjectStore>,
    outputs: Arc<dyn ObjectStore>,
    limits: Limits,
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

    let table = env::var("JOBS_TABLE").unwrap_or_else(|_| "imgopt-jobs-dev".to_string());
    let uploads_bucket =
        env::var("UPLOADS_BUCKET").unwrap_or_else(|_| "imgopt-uploads-dev".to_string());
    let outputs_bucket =
        env::var("OUTPUTS_BUCKET").unwrap_or_else(|_| "imgopt-outputs-dev".to_string());

    let jobs = DynamoJobStore::new(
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

    let app = Arc::new(App {
        jobs: Arc::new(jobs),
        uploads: Arc::new(uploads),
        outputs: Arc::new(outputs),
        limits: Limits {
            max_bytes: env_usize("MAX_UPLOAD_BYTES", 25 * 1024 * 1024),
            max_pixels: env_usize("MAX_PIXELS", 40_000_000) as u64,
            max_side: env_usize("MAX_SIDE", 12_000) as u32,
        },
    });

    run(service_fn(move |event: LambdaEvent<SqsEvent>| {
        let app = app.clone();
        async move { handler(app, event).await }
    }))
    .await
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
        info!(job_id = %job_id, "job not found; skipping");
        return Ok(Outcome::Done);
    };

    if matches!(
        job.status,
        JobStatus::Succeeded | JobStatus::Failed | JobStatus::Expired
    ) {
        info!(job_id = %job_id, status = %job.status, "job already finished; skipping");
        return Ok(Outcome::Done);
    }

    if app.jobs.claim(job_id, receive_count).await? == Claim::Skip {
        info!(job_id = %job_id, "job claim skipped; duplicate delivery");
        return Ok(Outcome::Done);
    }

    let result = run_pipeline(app, job_id, &job.source).await;
    match result {
        Ok(()) => Ok(Outcome::Done),
        Err(error) if error.retryable => {
            if receive_count >= 3 {
                error!(job_id = %job_id, code = %error.code, "retries exhausted; failing job");
                app.jobs.fail(job_id, &error.code, &error.message).await?;
            } else {
                app.jobs.release(job_id).await?;
            }
            Ok(Outcome::Retry)
        }
        Err(error) => {
            error!(job_id = %job_id, code = %error.code, "permanent job failure");
            app.jobs.fail(job_id, &error.code, &error.message).await?;
            Ok(Outcome::Done)
        }
    }
}

async fn run_pipeline(
    app: &App,
    job_id: uuid::Uuid,
    source: &imgopt_domain::SourceMeta,
) -> Result<(), WorkerError> {
    info!(job_id = %job_id, stage = "downloading", "stage start");
    let bytes = app.uploads.get(&source.key).await?;

    app.jobs.progress(job_id, JobStage::Validating, 25).await?;
    info!(job_id = %job_id, stage = "validating", "stage start");
    let processed = imgopt_imaging::process(&bytes, source.content_type, app.limits)?;

    app.jobs.progress(job_id, JobStage::Encoding, 60).await?;
    info!(job_id = %job_id, stage = "encoding", "stage start");

    app.jobs.progress(job_id, JobStage::Uploading, 80).await?;
    info!(job_id = %job_id, stage = "uploading", "stage start");

    let mut variants = Vec::with_capacity(processed.variants.len());
    for variant in processed.variants {
        let content_type = content_type_for_format(&variant.format);
        let key = output_key(job_id, variant.id);
        let filename = download_filename(&source.filename, variant.id, &variant.format);
        let disposition = format!("attachment; filename=\"{filename}\"");
        app.outputs
            .put(
                &key,
                variant.bytes.clone(),
                content_type,
                Some(&disposition),
            )
            .await?;
        variants.push(OutputVariant {
            id: variant.id,
            format: variant.format,
            label: variant.label,
            bytes: variant.bytes.len(),
            width: variant.width,
            height: variant.height,
            s3_key: key,
        });
    }

    app.jobs.progress(job_id, JobStage::Finalizing, 95).await?;
    info!(job_id = %job_id, stage = "finalizing", "stage start");
    app.jobs
        .succeed(job_id, processed.width, processed.height, &variants)
        .await?;
    info!(job_id = %job_id, stage = "done", "job succeeded");
    Ok(())
}

fn content_type_for_format(format: &str) -> &'static str {
    match format {
        "jpeg" => ContentType::Jpeg.mime(),
        "png" => ContentType::Png.mime(),
        "webp" => ContentType::Webp.mime(),
        "avif" => ContentType::Avif.mime(),
        _ => "application/octet-stream",
    }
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
    use std::io::Cursor;
    use std::sync::Mutex;

    use async_trait::async_trait;
    use imgopt_adapters::{JobStore, ObjectStore};
    use imgopt_domain::{
        Claim, JobSnapshot, JobStage, JobStatus, Limits, OutputVariant, SourceMeta,
    };

    #[derive(Default)]
    struct FakeJobs {
        job: Mutex<Option<JobSnapshot>>,
        skip_claim: bool,
        released: Mutex<bool>,
        failed: Mutex<Option<(String, String)>>,
        variants: Mutex<Vec<OutputVariant>>,
        stages: Mutex<Vec<JobStage>>,
    }

    impl FakeJobs {
        fn pending(id: uuid::Uuid, bytes: usize) -> Self {
            let job = JobSnapshot {
                id,
                status: JobStatus::PendingUpload,
                source: SourceMeta {
                    key: format!("uploads/{id}/original"),
                    content_type: ContentType::Png,
                    bytes,
                    filename: "test.png".to_string(),
                },
                attempts: 0,
            };
            Self {
                job: Mutex::new(Some(job)),
                ..Self::default()
            }
        }

        fn with_status(self, status: JobStatus) -> Self {
            if let Some(job) = self.job.lock().expect("job").as_mut() {
                job.status = status;
            }
            self
        }

        fn skip_claim(self) -> Self {
            Self {
                skip_claim: true,
                ..self
            }
        }
    }

    #[async_trait]
    impl JobStore for FakeJobs {
        async fn load(&self, _id: uuid::Uuid) -> Result<Option<JobSnapshot>, WorkerError> {
            Ok(self.job.lock().expect("job").clone())
        }

        async fn claim(&self, _id: uuid::Uuid, _attempts: u32) -> Result<Claim, WorkerError> {
            Ok(if self.skip_claim {
                Claim::Skip
            } else {
                Claim::Claimed
            })
        }

        async fn progress(
            &self,
            _id: uuid::Uuid,
            stage: JobStage,
            _progress: u8,
        ) -> Result<(), WorkerError> {
            self.stages.lock().expect("stages").push(stage);
            Ok(())
        }

        async fn succeed(
            &self,
            _id: uuid::Uuid,
            _width: u32,
            _height: u32,
            variants: &[OutputVariant],
        ) -> Result<(), WorkerError> {
            *self.variants.lock().expect("variants") = variants.to_vec();
            Ok(())
        }

        async fn fail(
            &self,
            _id: uuid::Uuid,
            code: &str,
            message: &str,
        ) -> Result<(), WorkerError> {
            *self.failed.lock().expect("failed") = Some((code.to_string(), message.to_string()));
            Ok(())
        }

        async fn release(&self, _id: uuid::Uuid) -> Result<(), WorkerError> {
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
            let mut objects = HashMap::new();
            objects.insert(key.to_string(), bytes);
            Self {
                objects: Mutex::new(objects),
            }
        }

        fn output_count(&self) -> usize {
            self.objects
                .lock()
                .expect("objects")
                .keys()
                .filter(|key| key.starts_with("outputs/"))
                .count()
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

    fn png_fixture() -> Vec<u8> {
        let image = image::RgbImage::from_fn(64, 64, |x, y| {
            image::Rgb([(x % 255) as u8, (y % 255) as u8, 90])
        });
        let mut bytes = Vec::new();
        image::DynamicImage::ImageRgb8(image)
            .write_to(&mut Cursor::new(&mut bytes), image::ImageFormat::Png)
            .expect("fixture");
        bytes
    }

    fn event_body(key: &str) -> String {
        serde_json::json!({
            "Records": [{
                "eventVersion": "2.0",
                "eventSource": "aws:s3",
                "awsRegion": "us-east-1",
                "eventTime": "2026-11-30T00:00:00.000Z",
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
                        "size": 1,
                        "versionId": "version",
                        "eTag": "etag",
                        "sequencer": "sequencer"
                    }
                }
            }]
        })
        .to_string()
    }

    fn app(jobs: std::sync::Arc<FakeJobs>, objects: std::sync::Arc<FakeObjects>) -> App {
        App {
            jobs,
            uploads: objects.clone(),
            outputs: objects,
            limits: Limits::default(),
        }
    }

    #[tokio::test]
    async fn success_writes_all_variants_and_marks_the_job() {
        let id = uuid::Uuid::new_v4();
        let source = png_fixture();
        let key = format!("uploads/{id}/original");
        let jobs = std::sync::Arc::new(FakeJobs::pending(id, source.len()));
        let objects = std::sync::Arc::new(FakeObjects::with(&key, source));

        let outcome = process_record(
            &app(jobs.clone(), objects.clone()),
            Some(&event_body(&key)),
            1,
        )
        .await
        .expect("record");

        assert_eq!(outcome, Outcome::Done);
        assert_eq!(objects.output_count(), 3);
        assert_eq!(jobs.variants.lock().expect("variants").len(), 3);
        assert!(jobs.failed.lock().expect("failed").is_none());
        assert!(!*jobs.released.lock().expect("released"));
    }

    #[tokio::test]
    async fn finished_jobs_are_skipped_without_writes() {
        let id = uuid::Uuid::new_v4();
        let key = format!("uploads/{id}/original");
        let jobs = std::sync::Arc::new(FakeJobs::pending(id, 10).with_status(JobStatus::Succeeded));
        let objects = std::sync::Arc::new(FakeObjects::default());

        let outcome = process_record(&app(jobs, objects.clone()), Some(&event_body(&key)), 1)
            .await
            .expect("record");

        assert_eq!(outcome, Outcome::Done);
        assert_eq!(objects.output_count(), 0);
    }

    #[tokio::test]
    async fn lost_claims_are_skipped_without_writes() {
        let id = uuid::Uuid::new_v4();
        let key = format!("uploads/{id}/original");
        let jobs = std::sync::Arc::new(FakeJobs::pending(id, 10).skip_claim());
        let objects = std::sync::Arc::new(FakeObjects::default());

        let outcome = process_record(&app(jobs, objects.clone()), Some(&event_body(&key)), 1)
            .await
            .expect("record");

        assert_eq!(outcome, Outcome::Done);
        assert_eq!(objects.output_count(), 0);
    }

    #[tokio::test]
    async fn missing_objects_are_released_for_retry() {
        let id = uuid::Uuid::new_v4();
        let key = format!("uploads/{id}/original");
        let jobs = std::sync::Arc::new(FakeJobs::pending(id, 10));
        let objects = std::sync::Arc::new(FakeObjects::default());

        let outcome = process_record(&app(jobs.clone(), objects), Some(&event_body(&key)), 1)
            .await
            .expect("record");

        assert_eq!(outcome, Outcome::Retry);
        assert!(*jobs.released.lock().expect("released"));
        assert!(jobs.failed.lock().expect("failed").is_none());
    }

    #[tokio::test]
    async fn exhausted_retries_fail_the_job() {
        let id = uuid::Uuid::new_v4();
        let key = format!("uploads/{id}/original");
        let jobs = std::sync::Arc::new(FakeJobs::pending(id, 10));
        let objects = std::sync::Arc::new(FakeObjects::default());

        let outcome = process_record(&app(jobs.clone(), objects), Some(&event_body(&key)), 3)
            .await
            .expect("record");

        assert_eq!(outcome, Outcome::Retry);
        let failed = jobs.failed.lock().expect("failed").clone();
        assert_eq!(failed.expect("failure").0, "s3_get_failed");
    }

    #[tokio::test]
    async fn permanent_image_errors_fail_the_job_once() {
        let id = uuid::Uuid::new_v4();
        let key = format!("uploads/{id}/original");
        let jobs = std::sync::Arc::new(FakeJobs::pending(id, 10));
        let objects = std::sync::Arc::new(FakeObjects::with(&key, b"not a png".to_vec()));

        let outcome = process_record(&app(jobs.clone(), objects), Some(&event_body(&key)), 1)
            .await
            .expect("record");

        assert_eq!(outcome, Outcome::Done);
        let failed = jobs.failed.lock().expect("failed").clone();
        assert_eq!(failed.expect("failure").0, "unsupported_image");
    }

    #[tokio::test]
    async fn unrelated_keys_and_invalid_bodies_are_ignored() {
        let jobs = std::sync::Arc::new(FakeJobs::default());
        let objects = std::sync::Arc::new(FakeObjects::default());
        let app = app(jobs, objects);

        let outcome = process_record(&app, Some(&event_body("uploads/not-a-uuid/original")), 1)
            .await
            .expect("record");
        assert_eq!(outcome, Outcome::Done);

        let error = process_record(&app, Some("not json"), 1)
            .await
            .expect_err("invalid body");
        assert_eq!(error.code, "invalid_s3_event");
    }
}
