use std::collections::HashMap;

use async_trait::async_trait;
use aws_sdk_dynamodb::error::ProvideErrorMetadata;
use aws_sdk_dynamodb::types::AttributeValue;
use aws_sdk_dynamodb::{Client as DynamoClient, error::SdkError};
use aws_sdk_s3::Client as S3Client;
use aws_sdk_s3::primitives::ByteStream;
use chrono::{SecondsFormat, Utc};
use imgopt_domain::{
    Claim, ContentType, JobSnapshot, JobStage, JobStatus, OutputVariant, SourceMeta, WorkerError,
};
use tracing::warn;
use uuid::Uuid;

const META_SK: &str = "META";

#[async_trait]
pub trait JobStore: Send + Sync {
    async fn load(&self, id: Uuid) -> Result<Option<JobSnapshot>, WorkerError>;
    async fn claim(&self, id: Uuid, attempts: u32) -> Result<Claim, WorkerError>;
    async fn progress(&self, id: Uuid, stage: JobStage, progress: u8) -> Result<(), WorkerError>;
    async fn succeed(
        &self,
        id: Uuid,
        width: u32,
        height: u32,
        variants: &[OutputVariant],
    ) -> Result<(), WorkerError>;
    async fn fail(&self, id: Uuid, code: &str, message: &str) -> Result<(), WorkerError>;
    async fn release(&self, id: Uuid) -> Result<(), WorkerError>;
}

#[async_trait]
pub trait ObjectStore: Send + Sync {
    async fn get(&self, key: &str) -> Result<Vec<u8>, WorkerError>;
    async fn put(
        &self,
        key: &str,
        body: Vec<u8>,
        content_type: &str,
        content_disposition: Option<&str>,
    ) -> Result<(), WorkerError>;
}

pub struct DynamoJobStore {
    client: DynamoClient,
    table: String,
}

impl DynamoJobStore {
    pub fn new(client: DynamoClient, table: impl Into<String>) -> Self {
        Self {
            client,
            table: table.into(),
        }
    }
}

#[async_trait]
impl JobStore for DynamoJobStore {
    async fn load(&self, id: Uuid) -> Result<Option<JobSnapshot>, WorkerError> {
        let response = self
            .client
            .get_item()
            .table_name(&self.table)
            .key("PK", AttributeValue::S(format!("JOB#{id}")))
            .key("SK", AttributeValue::S(META_SK.to_string()))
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
        let now = now_iso();
        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .key("PK", AttributeValue::S(format!("JOB#{id}")))
            .key("SK", AttributeValue::S(META_SK.to_string()))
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
            .expression_attribute_values(":now", AttributeValue::S(now))
            .expression_attribute_values(":attempts", AttributeValue::N(attempts.to_string()))
            .send()
            .await;

        match result {
            Ok(_) => Ok(Claim::Claimed),
            Err(error) if is_conditional_failure(&error) => Ok(Claim::Skip),
            Err(error) => Err(retryable("dynamodb_claim_failed", error)),
        }
    }

    async fn progress(&self, id: Uuid, stage: JobStage, progress: u8) -> Result<(), WorkerError> {
        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .key("PK", AttributeValue::S(format!("JOB#{id}")))
            .key("SK", AttributeValue::S(META_SK.to_string()))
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
                warn!(%id, "progress update skipped: job is no longer processing");
                Ok(())
            }
            Err(error) => Err(retryable("dynamodb_progress_failed", error)),
        }
    }

    async fn succeed(
        &self,
        id: Uuid,
        width: u32,
        height: u32,
        variants: &[OutputVariant],
    ) -> Result<(), WorkerError> {
        let values = variants
            .iter()
            .map(variant_to_attribute)
            .collect::<Vec<_>>();

        let result = self
            .client
            .update_item()
            .table_name(&self.table)
            .key("PK", AttributeValue::S(format!("JOB#{id}")))
            .key("SK", AttributeValue::S(META_SK.to_string()))
            .update_expression(
                "SET #status = :succeeded, #stage = :done, #progress = :progress, \
                 #variants = :variants, #updatedAt = :now, #source.#width = :width, \
                 #source.#height = :height",
            )
            .condition_expression("#status = :processing")
            .expression_attribute_names("#status", "status")
            .expression_attribute_names("#stage", "stage")
            .expression_attribute_names("#progress", "progress")
            .expression_attribute_names("#variants", "variants")
            .expression_attribute_names("#updatedAt", "updatedAt")
            .expression_attribute_names("#source", "source")
            .expression_attribute_names("#width", "width")
            .expression_attribute_names("#height", "height")
            .expression_attribute_values(":succeeded", AttributeValue::S("succeeded".into()))
            .expression_attribute_values(":done", AttributeValue::S("done".into()))
            .expression_attribute_values(":progress", AttributeValue::N("100".into()))
            .expression_attribute_values(":variants", AttributeValue::L(values))
            .expression_attribute_values(":now", AttributeValue::S(now_iso()))
            .expression_attribute_values(":width", AttributeValue::N(width.to_string()))
            .expression_attribute_values(":height", AttributeValue::N(height.to_string()))
            .expression_attribute_values(":processing", AttributeValue::S("processing".into()))
            .send()
            .await;

        match result {
            Ok(_) => Ok(()),
            Err(error) if is_conditional_failure(&error) => {
                warn!(%id, "succeed update skipped: job is no longer processing");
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
            .key("PK", AttributeValue::S(format!("JOB#{id}")))
            .key("SK", AttributeValue::S(META_SK.to_string()))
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
                warn!(%id, "fail update skipped: job is no longer processing");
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
            .key("PK", AttributeValue::S(format!("JOB#{id}")))
            .key("SK", AttributeValue::S(META_SK.to_string()))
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
                warn!(%id, "release update skipped: job is no longer processing");
                Ok(())
            }
            Err(error) => Err(retryable("dynamodb_release_failed", error)),
        }
    }
}

pub struct S3ObjectStore {
    client: S3Client,
    bucket: String,
}

impl S3ObjectStore {
    pub fn new(client: S3Client, bucket: impl Into<String>) -> Self {
        Self {
            client,
            bucket: bucket.into(),
        }
    }
}

#[async_trait]
impl ObjectStore for S3ObjectStore {
    async fn get(&self, key: &str) -> Result<Vec<u8>, WorkerError> {
        let response = self
            .client
            .get_object()
            .bucket(&self.bucket)
            .key(key)
            .send()
            .await
            .map_err(|error| retryable("s3_get_failed", error))?;

        let body = response
            .body
            .collect()
            .await
            .map_err(|error| retryable("s3_body_failed", error))?;
        Ok(body.into_bytes().to_vec())
    }

    async fn put(
        &self,
        key: &str,
        body: Vec<u8>,
        content_type: &str,
        content_disposition: Option<&str>,
    ) -> Result<(), WorkerError> {
        let mut request = self
            .client
            .put_object()
            .bucket(&self.bucket)
            .key(key)
            .body(ByteStream::from(body))
            .content_type(content_type)
            .cache_control("private, no-store");
        if let Some(value) = content_disposition {
            request = request.content_disposition(value);
        }
        request
            .send()
            .await
            .map_err(|error| retryable("s3_put_failed", error))?;
        Ok(())
    }
}

fn parse_snapshot(item: HashMap<String, AttributeValue>) -> Result<JobSnapshot, WorkerError> {
    let status = item
        .get("status")
        .and_then(|value| value.as_s().ok())
        .and_then(|value| JobStatus::parse(value))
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
        .and_then(|value| ContentType::from_mime(value))
        .ok_or_else(|| invalid_job("invalid source content type"))?;
    let bytes = source
        .get("bytes")
        .and_then(|value| value.as_n().ok())
        .and_then(|value| value.parse::<usize>().ok())
        .ok_or_else(|| invalid_job("invalid source bytes"))?;
    let filename = source
        .get("filename")
        .and_then(|value| value.as_s().ok())
        .cloned()
        .unwrap_or_else(|| "image".to_string());

    let attempts = item
        .get("attempts")
        .and_then(|value| value.as_n().ok())
        .and_then(|value| value.parse::<u32>().ok())
        .unwrap_or(0);

    let id = item
        .get("PK")
        .and_then(|value| value.as_s().ok())
        .and_then(|value| value.strip_prefix("JOB#"))
        .and_then(|value| Uuid::parse_str(value).ok())
        .ok_or_else(|| invalid_job("invalid partition key"))?;

    Ok(JobSnapshot {
        id,
        status,
        source: SourceMeta {
            key: key.clone(),
            content_type,
            bytes,
            filename,
        },
        attempts,
    })
}

fn variant_to_attribute(variant: &OutputVariant) -> AttributeValue {
    let mut map = HashMap::new();
    map.insert(
        "id".to_string(),
        AttributeValue::S(variant.id.as_str().to_string()),
    );
    map.insert(
        "format".to_string(),
        AttributeValue::S(variant.format.clone()),
    );
    map.insert(
        "label".to_string(),
        AttributeValue::S(variant.label.clone()),
    );
    map.insert(
        "bytes".to_string(),
        AttributeValue::N(variant.bytes.to_string()),
    );
    map.insert(
        "width".to_string(),
        AttributeValue::N(variant.width.to_string()),
    );
    map.insert(
        "height".to_string(),
        AttributeValue::N(variant.height.to_string()),
    );
    map.insert(
        "s3Key".to_string(),
        AttributeValue::S(variant.s3_key.clone()),
    );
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
