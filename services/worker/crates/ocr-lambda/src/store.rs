//! DynamoDB persistence for OCR jobs.
//!
//! Kept next to the OCR Lambda instead of `imgopt-adapters` so the image
//! worker's contract cannot accidentally change when OCR evolves. The item
//! shape is shared with the Python API through `docs/ocr.md`.

use std::collections::HashMap;

use async_trait::async_trait;
use aws_sdk_dynamodb::error::ProvideErrorMetadata;
use aws_sdk_dynamodb::types::AttributeValue;
use aws_sdk_dynamodb::{Client, error::SdkError};
use chrono::{SecondsFormat, Utc};
use imgopt_domain::{Claim, WorkerError};
use imgopt_ocr_domain::job::{
    OcrJobOutput, OcrJobSnapshot, OcrJobSource, OcrJobStage, OcrJobStatus, error_code,
};
use imgopt_ocr_domain::{OcrContentType, OcrError};
use tracing::warn;
use uuid::Uuid;

const META_SK: &str = "META";

#[async_trait]
pub trait OcrJobStore: Send + Sync {
    async fn load(&self, id: Uuid) -> Result<Option<OcrJobSnapshot>, WorkerError>;
    async fn claim(&self, id: Uuid, attempts: u32) -> Result<Claim, WorkerError>;
    async fn progress(&self, id: Uuid, stage: OcrJobStage, progress: u8)
    -> Result<(), WorkerError>;
    async fn succeed(&self, id: Uuid, output: &OcrJobOutput) -> Result<(), WorkerError>;
    async fn fail(&self, id: Uuid, code: &str, message: &str) -> Result<(), WorkerError>;
    async fn release(&self, id: Uuid) -> Result<(), WorkerError>;
}

pub struct DynamoOcrJobStore {
    client: Client,
    table: String,
}

impl DynamoOcrJobStore {
    pub fn new(client: Client, table: impl Into<String>) -> Self {
        Self {
            client,
            table: table.into(),
        }
    }

    fn key(id: Uuid) -> HashMap<String, AttributeValue> {
        HashMap::from([
            ("PK".to_string(), AttributeValue::S(format!("OCR_JOB#{id}"))),
            ("SK".to_string(), AttributeValue::S(META_SK.to_string())),
        ])
    }
}

#[async_trait]
impl OcrJobStore for DynamoOcrJobStore {
    async fn load(&self, id: Uuid) -> Result<Option<OcrJobSnapshot>, WorkerError> {
        let response = self
            .client
            .get_item()
            .table_name(&self.table)
            .set_key(Some(Self::key(id)))
            .consistent_read(true)
            .send()
            .await
            .map_err(|error| retryable("dynamodb_read_failed", error))?;

        let Some(item) = response.item else {
            return Ok(None);
        };
        parse_snapshot(item).map(Some)
    }

    async fn claim(&self, id: Uuid, attempts: u32) -> Result<Claim, WorkerError> {
        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .set_key(Some(Self::key(id)))
            .update_expression(
                "SET #status = :processing, #stage = :downloading, #progress = :progress, \
                 #updatedAt = :now, #processingStartedAt = :now, #attempts = :attempts",
            )
            .condition_expression(
                "#status = :pending OR (#status = :processing AND #attempts < :attempts)",
            )
            .expression_attribute_names("#status", "status")
            .expression_attribute_names("#stage", "stage")
            .expression_attribute_names("#progress", "progress")
            .expression_attribute_names("#updatedAt", "updatedAt")
            .expression_attribute_names("#processingStartedAt", "processingStartedAt")
            .expression_attribute_names("#attempts", "attempts")
            .expression_attribute_values(":processing", AttributeValue::S("processing".into()))
            .expression_attribute_values(":pending", AttributeValue::S("pending_upload".into()))
            .expression_attribute_values(":downloading", AttributeValue::S("downloading".into()))
            .expression_attribute_values(":progress", AttributeValue::N("5".into()))
            .expression_attribute_values(":now", AttributeValue::S(now_iso()))
            .expression_attribute_values(":attempts", AttributeValue::N(attempts.to_string()))
            .send()
            .await;

        match result {
            Ok(_) => Ok(Claim::Claimed),
            Err(error) if is_conditional_failure(&error) => Ok(Claim::Skip),
            Err(error) => Err(retryable("dynamodb_claim_failed", error)),
        }
    }

    async fn progress(
        &self,
        id: Uuid,
        stage: OcrJobStage,
        progress: u8,
    ) -> Result<(), WorkerError> {
        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .set_key(Some(Self::key(id)))
            .update_expression("SET #stage = :stage, #progress = :progress, #updatedAt = :now")
            .condition_expression("#status = :processing")
            .expression_attribute_names("#stage", "stage")
            .expression_attribute_names("#progress", "progress")
            .expression_attribute_names("#updatedAt", "updatedAt")
            .expression_attribute_names("#status", "status")
            .expression_attribute_values(":stage", AttributeValue::S(stage.as_str().into()))
            .expression_attribute_values(":progress", AttributeValue::N(progress.to_string()))
            .expression_attribute_values(":now", AttributeValue::S(now_iso()))
            .expression_attribute_values(":processing", AttributeValue::S("processing".into()))
            .send()
            .await;

        match result {
            Ok(_) => Ok(()),
            Err(error) if is_conditional_failure(&error) => {
                warn!(job_ref = %crate::job_ref(id), "ocr progress update skipped: job is no longer processing");
                Ok(())
            }
            Err(error) => Err(retryable("dynamodb_progress_failed", error)),
        }
    }

    async fn succeed(&self, id: Uuid, output: &OcrJobOutput) -> Result<(), WorkerError> {
        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .set_key(Some(Self::key(id)))
            .update_expression(
                "SET #status = :succeeded, #stage = :done, #progress = :progress, \
                 #output = :output, #updatedAt = :now",
            )
            .condition_expression("#status = :processing")
            .expression_attribute_names("#status", "status")
            .expression_attribute_names("#stage", "stage")
            .expression_attribute_names("#progress", "progress")
            .expression_attribute_names("#output", "output")
            .expression_attribute_names("#updatedAt", "updatedAt")
            .expression_attribute_values(":succeeded", AttributeValue::S("succeeded".into()))
            .expression_attribute_values(":done", AttributeValue::S("done".into()))
            .expression_attribute_values(":progress", AttributeValue::N("100".into()))
            .expression_attribute_values(":output", output_to_attribute(output))
            .expression_attribute_values(":now", AttributeValue::S(now_iso()))
            .expression_attribute_values(":processing", AttributeValue::S("processing".into()))
            .send()
            .await;

        match result {
            Ok(_) => Ok(()),
            Err(error) if is_conditional_failure(&error) => {
                warn!(job_ref = %crate::job_ref(id), "ocr succeed update skipped: job is no longer processing");
                Ok(())
            }
            Err(error) => Err(retryable("dynamodb_succeed_failed", error)),
        }
    }

    async fn fail(&self, id: Uuid, code: &str, message: &str) -> Result<(), WorkerError> {
        let mut error_map = HashMap::new();
        error_map.insert("code".to_string(), AttributeValue::S(code.to_string()));
        error_map.insert(
            "message".to_string(),
            AttributeValue::S(message.to_string()),
        );

        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .set_key(Some(Self::key(id)))
            .update_expression(
                "SET #status = :failed, #error = :error, #updatedAt = :now REMOVE #stage",
            )
            .condition_expression("#status = :processing")
            .expression_attribute_names("#status", "status")
            .expression_attribute_names("#error", "error")
            .expression_attribute_names("#updatedAt", "updatedAt")
            .expression_attribute_names("#stage", "stage")
            .expression_attribute_values(":failed", AttributeValue::S("failed".into()))
            .expression_attribute_values(":error", AttributeValue::M(error_map))
            .expression_attribute_values(":now", AttributeValue::S(now_iso()))
            .expression_attribute_values(":processing", AttributeValue::S("processing".into()))
            .send()
            .await;

        match result {
            Ok(_) => Ok(()),
            Err(error) if is_conditional_failure(&error) => {
                warn!(job_ref = %crate::job_ref(id), "ocr fail update skipped: job is no longer processing");
                Ok(())
            }
            Err(error) => Err(retryable("dynamodb_fail_failed", error)),
        }
    }

    async fn release(&self, id: Uuid) -> Result<(), WorkerError> {
        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .set_key(Some(Self::key(id)))
            .update_expression(
                "SET #status = :pending, #progress = :zero, #updatedAt = :now REMOVE #stage",
            )
            .condition_expression("#status = :processing")
            .expression_attribute_names("#status", "status")
            .expression_attribute_names("#progress", "progress")
            .expression_attribute_names("#updatedAt", "updatedAt")
            .expression_attribute_names("#stage", "stage")
            .expression_attribute_values(":pending", AttributeValue::S("pending_upload".into()))
            .expression_attribute_values(":zero", AttributeValue::N("0".into()))
            .expression_attribute_values(":now", AttributeValue::S(now_iso()))
            .expression_attribute_values(":processing", AttributeValue::S("processing".into()))
            .send()
            .await;

        match result {
            Ok(_) => Ok(()),
            Err(error) if is_conditional_failure(&error) => {
                warn!(job_ref = %crate::job_ref(id), "ocr release update skipped: job is no longer processing");
                Ok(())
            }
            Err(error) => Err(retryable("dynamodb_release_failed", error)),
        }
    }
}

fn parse_snapshot(item: HashMap<String, AttributeValue>) -> Result<OcrJobSnapshot, WorkerError> {
    let status = item
        .get("status")
        .and_then(|value| value.as_s().ok())
        .and_then(|value| OcrJobStatus::parse(value))
        .ok_or_else(|| invalid_job("missing status"))?;

    let source = item
        .get("source")
        .and_then(|value| value.as_m().ok())
        .ok_or_else(|| invalid_job("missing source"))?;
    let key = source
        .get("key")
        .and_then(|value| value.as_s().ok())
        .ok_or_else(|| invalid_job("missing source key"))?;
    let content_type = source
        .get("contentType")
        .and_then(|value| value.as_s().ok())
        .and_then(|value| OcrContentType::from_mime(value))
        .ok_or_else(|| invalid_job("invalid source content type"))?;
    let bytes = source
        .get("bytes")
        .and_then(|value| value.as_n().ok())
        .and_then(|value| value.parse::<u64>().ok())
        .ok_or_else(|| invalid_job("invalid source bytes"))?;
    let filename = source
        .get("filename")
        .and_then(|value| value.as_s().ok())
        .cloned()
        .unwrap_or_else(|| "document".to_string());

    let attempts = item
        .get("attempts")
        .and_then(|value| value.as_n().ok())
        .and_then(|value| value.parse::<u32>().ok())
        .unwrap_or(0);

    let id = item
        .get("PK")
        .and_then(|value| value.as_s().ok())
        .and_then(|value| value.strip_prefix("OCR_JOB#"))
        .and_then(|value| Uuid::parse_str(value).ok())
        .ok_or_else(|| invalid_job("invalid partition key"))?;

    Ok(OcrJobSnapshot {
        id,
        status,
        source: OcrJobSource {
            key: key.clone(),
            filename,
            content_type,
            bytes,
        },
        attempts,
    })
}

fn output_to_attribute(output: &OcrJobOutput) -> AttributeValue {
    let mut map = HashMap::from([
        (
            "jsonKey".to_string(),
            AttributeValue::S(output.json_key.clone()),
        ),
        (
            "markdownKey".to_string(),
            AttributeValue::S(output.markdown_key.clone()),
        ),
        (
            "jsonBytes".to_string(),
            AttributeValue::N(output.json_bytes.to_string()),
        ),
        (
            "markdownBytes".to_string(),
            AttributeValue::N(output.markdown_bytes.to_string()),
        ),
        (
            "pages".to_string(),
            AttributeValue::N(output.pages.to_string()),
        ),
        (
            "textPages".to_string(),
            AttributeValue::N(output.text_pages.to_string()),
        ),
        (
            "ocrPages".to_string(),
            AttributeValue::N(output.ocr_pages.to_string()),
        ),
        (
            "durationMs".to_string(),
            AttributeValue::N(output.duration_ms.to_string()),
        ),
    ]);
    if let Some(confidence) = output.confidence.filter(|value| value.is_finite()) {
        map.insert(
            "confidence".to_string(),
            AttributeValue::N(confidence.to_string()),
        );
    }
    AttributeValue::M(map)
}

fn is_conditional_failure<E, R>(error: &SdkError<E, R>) -> bool
where
    E: ProvideErrorMetadata,
{
    error
        .as_service_error()
        .and_then(ProvideErrorMetadata::code)
        == Some("ConditionalCheckFailedException")
}

fn invalid_job(message: &str) -> WorkerError {
    WorkerError::permanent("invalid_job", message)
}

fn retryable(code: &str, error: impl std::fmt::Display) -> WorkerError {
    WorkerError::retryable(code, error.to_string())
}

fn now_iso() -> String {
    Utc::now().to_rfc3339_opts(SecondsFormat::Secs, true)
}

/// Convert a pipeline error into the worker classification used by SQS retries.
pub fn worker_error(error: OcrError) -> WorkerError {
    let code = error_code(&error);
    if error.is_permanent() {
        WorkerError::permanent(code, error.to_string())
    } else {
        WorkerError::retryable(code, error.to_string())
    }
}
