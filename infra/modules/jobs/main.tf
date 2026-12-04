locals {
  jobs_table     = "${var.project_name}-jobs-${var.environment}"
  ocr_jobs_table = "${var.project_name}-ocr-jobs-${var.environment}"
  uploads_bucket = "${var.project_name}-uploads-${var.environment}"
  outputs_bucket = "${var.project_name}-outputs-${var.environment}"
  jobs_queue     = "${var.project_name}-jobs-${var.environment}"
  jobs_dlq       = "${var.project_name}-jobs-dlq-${var.environment}"
  ocr_queue      = "${var.project_name}-ocr-jobs-${var.environment}"
  ocr_dlq        = "${var.project_name}-ocr-jobs-dlq-${var.environment}"
  common_tags = merge(var.tags, {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  })
}

resource "aws_dynamodb_table" "jobs" {
  name         = local.jobs_table
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }

  attribute {
    name = "SK"
    type = "S"
  }

  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = false
  }

  deletion_protection_enabled = var.environment == "prod"
  tags                        = local.common_tags
}

resource "aws_dynamodb_table" "ocr_jobs" {
  count = var.enable_ocr ? 1 : 0

  name         = local.ocr_jobs_table
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }

  attribute {
    name = "SK"
    type = "S"
  }

  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = false
  }

  deletion_protection_enabled = var.environment == "prod"
  tags                        = local.common_tags
}

resource "aws_sqs_queue" "dlq" {
  name                       = local.jobs_dlq
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true
  visibility_timeout_seconds = 30
  tags                       = local.common_tags
}

resource "aws_sqs_queue" "jobs" {
  name                       = local.jobs_queue
  message_retention_seconds  = 345600
  visibility_timeout_seconds = 720
  sqs_managed_sse_enabled    = true
  tags                       = local.common_tags

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}

data "aws_iam_policy_document" "queue" {
  statement {
    sid       = "S3UploadEvents"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.jobs.arn]

    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3_bucket.uploads.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "jobs" {
  queue_url = aws_sqs_queue.jobs.id
  policy    = data.aws_iam_policy_document.queue.json
}

resource "aws_sqs_queue" "ocr_dlq" {
  count = var.enable_ocr ? 1 : 0

  name                       = local.ocr_dlq
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true
  visibility_timeout_seconds = 30
  tags                       = local.common_tags
}

resource "aws_sqs_queue" "ocr" {
  count = var.enable_ocr ? 1 : 0

  name                       = local.ocr_queue
  message_retention_seconds  = 345600
  visibility_timeout_seconds = 5400
  sqs_managed_sse_enabled    = true
  tags                       = local.common_tags

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.ocr_dlq[0].arn
    maxReceiveCount     = 3
  })
}

data "aws_iam_policy_document" "ocr_queue" {
  count = var.enable_ocr ? 1 : 0

  statement {
    sid       = "S3UploadEvents"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.ocr[0].arn]

    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3_bucket.uploads.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "ocr" {
  count = var.enable_ocr ? 1 : 0

  queue_url = aws_sqs_queue.ocr[0].id
  policy    = data.aws_iam_policy_document.ocr_queue[0].json
}

resource "aws_s3_bucket" "uploads" {
  bucket        = local.uploads_bucket
  force_destroy = var.force_destroy
  tags          = local.common_tags
}

resource "aws_s3_bucket" "outputs" {
  bucket        = local.outputs_bucket
  force_destroy = var.force_destroy
  tags          = local.common_tags
}

resource "aws_s3_bucket_public_access_block" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_public_access_block" "outputs" {
  bucket = aws_s3_bucket.outputs.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_ownership_controls" "outputs" {
  bucket = aws_s3_bucket.outputs.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "outputs" {
  bucket = aws_s3_bucket.outputs.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_cors_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["POST"]
    allowed_origins = var.uploads_cors_origins
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  rule {
    id     = "expire-uploads"
    status = "Enabled"

    filter {
      prefix = "uploads/"
    }

    expiration {
      days = 1
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  rule {
    id     = "expire-ocr-uploads"
    status = "Enabled"

    filter {
      prefix = "ocr/uploads/"
    }

    expiration {
      days = 1
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "outputs" {
  bucket = aws_s3_bucket.outputs.id

  rule {
    id     = "expire-outputs"
    status = "Enabled"

    filter {
      prefix = "outputs/"
    }

    expiration {
      days = 2
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "uploads_tls" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.uploads.arn, "${aws_s3_bucket.uploads.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "uploads" {
  bucket = aws_s3_bucket.uploads.id
  policy = data.aws_iam_policy_document.uploads_tls.json

  depends_on = [aws_s3_bucket_public_access_block.uploads]
}

resource "aws_s3_bucket_notification" "uploads" {
  bucket = aws_s3_bucket.uploads.id

  queue {
    queue_arn     = aws_sqs_queue.jobs.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "uploads/"
  }

  dynamic "queue" {
    for_each = var.enable_ocr ? [1] : []

    content {
      id            = "ocr-uploads"
      queue_arn     = aws_sqs_queue.ocr[0].arn
      events        = ["s3:ObjectCreated:*"]
      filter_prefix = "ocr/uploads/"
    }
  }

  depends_on = [aws_sqs_queue_policy.jobs, aws_sqs_queue_policy.ocr]
}
