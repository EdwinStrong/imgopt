locals {
  function_name = "${var.project_name}-ocr-worker-${var.environment}"
  # Keep the role inside the deploy policy's ${project_name}-worker-* scope.
  role_name = "${var.project_name}-worker-ocr-${var.environment}"
  tags = merge(var.tags, {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  })
}

resource "aws_cloudwatch_log_group" "ocr" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 7
  tags              = local.tags
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ocr" {
  name                 = local.role_name
  assume_role_policy   = data.aws_iam_policy_document.assume.json
  permissions_boundary = var.permissions_boundary_arn
  tags                 = local.tags
}

data "aws_iam_policy_document" "ocr" {
  statement {
    sid       = "ReadUploads"
    actions   = ["s3:GetObject"]
    resources = ["${var.uploads_bucket_arn}/ocr/uploads/*"]
  }

  statement {
    sid       = "WriteOutputs"
    actions   = ["s3:PutObject"]
    resources = ["${var.outputs_bucket_arn}/outputs/ocr/*"]
  }

  statement {
    sid = "OcrJobsTable"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:UpdateItem",
    ]
    resources = [var.ocr_jobs_table_arn]
  }

  statement {
    sid       = "ConsumeQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [var.queue_arn]
  }

  statement {
    sid = "Logs"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents",
    ]
    resources = ["${aws_cloudwatch_log_group.ocr.arn}:*"]
  }
}

resource "aws_iam_role_policy" "ocr" {
  name   = "${var.project_name}-ocr-worker"
  role   = aws_iam_role.ocr.id
  policy = data.aws_iam_policy_document.ocr.json
}

resource "aws_lambda_function" "ocr" {
  function_name                  = local.function_name
  description                    = "imgopt Rust OCR pipeline (PP-OCRv6)"
  role                           = aws_iam_role.ocr.arn
  runtime                        = "provided.al2023"
  handler                        = "bootstrap"
  architectures                  = ["x86_64"]
  filename                       = var.artifact_path
  source_code_hash               = filebase64sha256(var.artifact_path)
  memory_size                    = var.memory_size
  timeout                        = var.timeout
  reserved_concurrent_executions = var.reserved_concurrency
  tags                           = local.tags

  environment {
    variables = {
      OCR_JOBS_TABLE  = var.ocr_jobs_table_name
      UPLOADS_BUCKET  = var.uploads_bucket_name
      OUTPUTS_BUCKET  = var.outputs_bucket_name
      OCR_MODELS_DIR  = "/var/task/models"
      LD_LIBRARY_PATH = "/var/task"
      PDFIUM_LIB_PATH = "/var/task"
      OCR_WORKERS     = tostring(var.workers)
      OCR_THREADS     = "1"
      OCR_MODEL_SIZE  = "small"
      OCR_DPI         = "300"
      OCR_OPT_LEVEL   = "3"
      RUST_LOG        = "info"
    }
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.ocr.name
  }

  depends_on = [aws_cloudwatch_log_group.ocr]
}

resource "aws_lambda_event_source_mapping" "ocr" {
  event_source_arn        = var.queue_arn
  function_name           = aws_lambda_function.ocr.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
}
