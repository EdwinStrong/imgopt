//! Job state shared by the OCR API contract and the OCR Lambda.
//!
//! The image pipeline has its own `imgopt-domain` job aggregate. OCR jobs are
//! deliberately separate: different inputs, stages, outputs and limits. The
//! DynamoDB item shape is camelCase so the Python API and the Rust worker can
//! read the same table without a translation layer.

use std::fmt;

use serde::{Deserialize, Serialize};
use uuid::Uuid;

use crate::OcrContentType;

/// Prefix for OCR uploads in the shared uploads bucket.
pub const UPLOAD_PREFIX: &str = "ocr/uploads";
/// Prefix for OCR artifacts in the shared outputs bucket. It starts with
/// `outputs/` so the existing output lifecycle and the local edge route apply.
pub const OUTPUT_PREFIX: &str = "outputs/ocr";

/// Lifecycle of one OCR job.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OcrJobStatus {
    PendingUpload,
    Processing,
    Succeeded,
    Failed,
    Expired,
}

impl OcrJobStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::PendingUpload => "pending_upload",
            Self::Processing => "processing",
            Self::Succeeded => "succeeded",
            Self::Failed => "failed",
            Self::Expired => "expired",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "pending_upload" => Some(Self::PendingUpload),
            "processing" => Some(Self::Processing),
            "succeeded" => Some(Self::Succeeded),
            "failed" => Some(Self::Failed),
            "expired" => Some(Self::Expired),
            _ => None,
        }
    }

    pub fn is_finished(self) -> bool {
        matches!(self, Self::Succeeded | Self::Failed | Self::Expired)
    }
}

impl fmt::Display for OcrJobStatus {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.as_str())
    }
}

/// Coarse worker stage reported to the UI.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OcrJobStage {
    Downloading,
    Validating,
    Rendering,
    Recognizing,
    Uploading,
    Finalizing,
    Done,
}

impl OcrJobStage {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Downloading => "downloading",
            Self::Validating => "validating",
            Self::Rendering => "rendering",
            Self::Recognizing => "recognizing",
            Self::Uploading => "uploading",
            Self::Finalizing => "finalizing",
            Self::Done => "done",
        }
    }
}

/// Source object recorded when the API creates the job.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OcrJobSource {
    pub key: String,
    pub filename: String,
    pub content_type: OcrContentType,
    pub bytes: u64,
}

/// Artifact metadata persisted on success.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OcrJobOutput {
    pub json_key: String,
    pub markdown_key: String,
    pub json_bytes: u64,
    pub markdown_bytes: u64,
    pub pages: u32,
    pub text_pages: u32,
    pub ocr_pages: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub confidence: Option<f32>,
    pub duration_ms: u64,
}

/// Minimal job view the Lambda needs before running the pipeline.
#[derive(Debug, Clone, PartialEq)]
pub struct OcrJobSnapshot {
    pub id: Uuid,
    pub status: OcrJobStatus,
    pub source: OcrJobSource,
    pub attempts: u32,
}

/// Stable S3 key for an uploaded PDF/PNG/JPEG.
pub fn upload_key(job_id: Uuid) -> String {
    format!("{UPLOAD_PREFIX}/{job_id}/original")
}

/// Stable S3 key for the OCR JSON document.
pub fn json_key(job_id: Uuid) -> String {
    format!("{OUTPUT_PREFIX}/{job_id}/document.json")
}

/// Stable S3 key for the OCR Markdown document.
pub fn markdown_key(job_id: Uuid) -> String {
    format!("{OUTPUT_PREFIX}/{job_id}/document.md")
}

/// Extracts the UUID from `ocr/uploads/{uuid}/original`.
pub fn parse_upload_key(key: &str) -> Option<Uuid> {
    let mut parts = key.split('/');
    if parts.next()? != "ocr" || parts.next()? != "uploads" {
        return None;
    }
    let id = parts.next()?;
    if parts.next()? != "original" || parts.next().is_some() {
        return None;
    }
    Uuid::parse_str(id).ok()
}

/// Machine-readable failure code for a pipeline error. Kept here so the worker
/// and the HTTP contract cannot drift.
pub fn error_code(error: &crate::OcrError) -> &'static str {
    error.code()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builds_and_parses_ocr_keys() {
        let id = Uuid::new_v4();
        assert_eq!(upload_key(id), format!("ocr/uploads/{id}/original"));
        assert_eq!(json_key(id), format!("outputs/ocr/{id}/document.json"));
        assert_eq!(markdown_key(id), format!("outputs/ocr/{id}/document.md"));
        assert_eq!(
            parse_upload_key(&format!("ocr/uploads/{id}/original")),
            Some(id)
        );
        assert_eq!(parse_upload_key(&format!("uploads/{id}/original")), None);
        assert_eq!(
            parse_upload_key(&format!("ocr/uploads/{id}/original.pdf")),
            None
        );
        assert_eq!(
            parse_upload_key("outputs/ocr/not-a-uuid/document.json"),
            None
        );
    }

    #[test]
    fn job_status_round_trips_and_finishes() {
        for status in [
            OcrJobStatus::PendingUpload,
            OcrJobStatus::Processing,
            OcrJobStatus::Succeeded,
            OcrJobStatus::Failed,
            OcrJobStatus::Expired,
        ] {
            assert_eq!(OcrJobStatus::parse(status.as_str()), Some(status));
        }
        assert!(OcrJobStatus::Succeeded.is_finished());
        assert!(OcrJobStatus::Failed.is_finished());
        assert!(OcrJobStatus::Expired.is_finished());
        assert!(!OcrJobStatus::Processing.is_finished());
        assert_eq!(OcrJobStatus::PendingUpload.to_string(), "pending_upload");
    }

    #[test]
    fn stages_have_stable_names() {
        assert_eq!(OcrJobStage::Downloading.as_str(), "downloading");
        assert_eq!(OcrJobStage::Recognizing.as_str(), "recognizing");
        assert_eq!(OcrJobStage::Finalizing.as_str(), "finalizing");
    }
}
