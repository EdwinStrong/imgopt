use std::fmt;

use serde::{Deserialize, Serialize};
use thiserror::Error;
use uuid::Uuid;

/// Image formats accepted by the worker. GIF, HEIC, SVG and PDF are rejected.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ContentType {
    Jpeg,
    Png,
    Webp,
    Avif,
}

impl ContentType {
    pub fn from_mime(value: &str) -> Option<Self> {
        match value.trim().to_ascii_lowercase().as_str() {
            "image/jpeg" | "image/jpg" => Some(Self::Jpeg),
            "image/png" => Some(Self::Png),
            "image/webp" => Some(Self::Webp),
            "image/avif" => Some(Self::Avif),
            _ => None,
        }
    }

    pub fn mime(self) -> &'static str {
        match self {
            Self::Jpeg => "image/jpeg",
            Self::Png => "image/png",
            Self::Webp => "image/webp",
            Self::Avif => "image/avif",
        }
    }

    pub fn format(self) -> &'static str {
        match self {
            Self::Jpeg => "jpeg",
            Self::Png => "png",
            Self::Webp => "webp",
            Self::Avif => "avif",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum JobStatus {
    PendingUpload,
    Processing,
    Succeeded,
    Failed,
    Expired,
}

impl JobStatus {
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
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum JobStage {
    Downloading,
    Validating,
    Resizing,
    Encoding,
    Uploading,
    Finalizing,
    Done,
}

impl JobStage {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Downloading => "downloading",
            Self::Validating => "validating",
            Self::Resizing => "resizing",
            Self::Encoding => "encoding",
            Self::Uploading => "uploading",
            Self::Finalizing => "finalizing",
            Self::Done => "done",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum VariantId {
    Optimized,
    Avif,
    Thumb,
    Webp,
}

impl VariantId {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Optimized => "optimized",
            Self::Avif => "avif",
            Self::Thumb => "thumb",
            Self::Webp => "webp",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "optimized" => Some(Self::Optimized),
            "avif" => Some(Self::Avif),
            "thumb" => Some(Self::Thumb),
            "webp" => Some(Self::Webp),
            _ => None,
        }
    }
}

/// A variant ready to be written to DynamoDB. `s3Key` matches the JSON contract.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct OutputVariant {
    pub id: VariantId,
    pub format: String,
    pub label: String,
    pub bytes: usize,
    pub width: u32,
    pub height: u32,
    pub s3_key: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SourceMeta {
    pub key: String,
    pub content_type: ContentType,
    pub bytes: usize,
    pub filename: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JobSnapshot {
    pub id: Uuid,
    pub status: JobStatus,
    pub source: SourceMeta,
    pub attempts: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Claim {
    Claimed,
    Skip,
}

/// Limits enforced before decoding. The API validates the same values.
#[derive(Debug, Clone, Copy)]
pub struct Limits {
    pub max_bytes: usize,
    pub max_pixels: u64,
    pub max_side: u32,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            max_bytes: 25 * 1024 * 1024,
            max_pixels: 40_000_000,
            max_side: 12_000,
        }
    }
}

impl Limits {
    pub fn validate_bytes(self, bytes: usize) -> Result<(), WorkerError> {
        if bytes == 0 {
            return Err(WorkerError::permanent(
                "empty_upload",
                "The uploaded file is empty.",
            ));
        }
        if bytes > self.max_bytes {
            return Err(WorkerError::permanent(
                "upload_too_large",
                "The uploaded file exceeds the size limit.",
            ));
        }
        Ok(())
    }

    pub fn validate_dimensions(self, width: u32, height: u32) -> Result<(), WorkerError> {
        if width == 0 || height == 0 {
            return Err(WorkerError::permanent(
                "invalid_dimensions",
                "The image has invalid dimensions.",
            ));
        }
        if width > self.max_side || height > self.max_side {
            return Err(WorkerError::permanent(
                "image_too_large",
                "The image exceeds the maximum side length.",
            ));
        }
        if u64::from(width) * u64::from(height) > self.max_pixels {
            return Err(WorkerError::permanent(
                "image_too_large",
                "The image exceeds the maximum pixel count.",
            ));
        }
        Ok(())
    }
}

#[derive(Debug, Error)]
#[error("{message}")]
pub struct WorkerError {
    pub code: String,
    pub message: String,
    pub retryable: bool,
}

impl WorkerError {
    pub fn permanent(code: impl Into<String>, message: impl Into<String>) -> Self {
        Self {
            code: code.into(),
            message: message.into(),
            retryable: false,
        }
    }

    pub fn retryable(code: impl Into<String>, message: impl Into<String>) -> Self {
        Self {
            code: code.into(),
            message: message.into(),
            retryable: true,
        }
    }
}

impl fmt::Display for JobStatus {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        let value = match self {
            Self::PendingUpload => "pending_upload",
            Self::Processing => "processing",
            Self::Succeeded => "succeeded",
            Self::Failed => "failed",
            Self::Expired => "expired",
        };
        formatter.write_str(value)
    }
}

/// Extracts the UUID from `uploads/{uuid}/original`.
pub fn parse_upload_key(key: &str) -> Option<Uuid> {
    let mut parts = key.split('/');
    if parts.next()? != "uploads" {
        return None;
    }
    let id = parts.next()?;
    if parts.next()? != "original" || parts.next().is_some() {
        return None;
    }
    Uuid::parse_str(id).ok()
}

pub fn output_key(job_id: Uuid, variant: VariantId) -> String {
    format!("outputs/{job_id}/{}", variant.as_str())
}

/// ASCII-safe attachment name used as S3 Content-Disposition metadata.
pub fn download_filename(source_filename: &str, variant: VariantId, format: &str) -> String {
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
        "image"
    } else {
        &safe[..safe.len().min(80)]
    };
    let extension = match format {
        "jpeg" => "jpg",
        other => other,
    };
    format!("{stem}-{}.{extension}", variant.as_str())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_only_expected_upload_keys() {
        let id = Uuid::new_v4();
        assert_eq!(
            parse_upload_key(&format!("uploads/{id}/original")),
            Some(id)
        );
        assert_eq!(
            parse_upload_key(&format!("uploads/{id}/original.jpg")),
            None
        );
        assert_eq!(parse_upload_key(&format!("uploads/{id}/other")), None);
        assert_eq!(parse_upload_key("uploads/not-a-uuid/original"), None);
        assert_eq!(parse_upload_key("outputs/x/original"), None);
    }

    #[test]
    fn limits_reject_oversized_images() {
        let limits = Limits::default();
        assert!(limits.validate_dimensions(4000, 3000).is_ok());
        assert!(limits.validate_dimensions(12_001, 10).is_err());
        assert!(limits.validate_dimensions(8000, 6000).is_err());
        assert!(limits.validate_bytes(0).is_err());
        assert!(limits.validate_bytes(25 * 1024 * 1024 + 1).is_err());
    }

    #[test]
    fn content_types_round_trip() {
        for value in [
            ContentType::Jpeg,
            ContentType::Png,
            ContentType::Webp,
            ContentType::Avif,
        ] {
            assert_eq!(ContentType::from_mime(value.mime()), Some(value));
        }
        assert_eq!(ContentType::from_mime("image/gif"), None);
    }

    #[test]
    fn download_names_are_ascii_safe() {
        assert_eq!(
            download_filename("foto.jpg", VariantId::Avif, "avif"),
            "foto-avif.avif"
        );
        assert_eq!(
            download_filename("../../mi foto.png", VariantId::Optimized, "png"),
            "mi-foto-optimized.png"
        );
    }
}
