data "aws_caller_identity" "current" {}

locals {
  function_name = "${var.project_name}-api-${var.environment}"
  role_name     = "${var.project_name}-api-${var.environment}"
  tags = merge(var.tags, {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  })
}

resource "aws_cloudwatch_log_group" "api" {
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

resource "aws_iam_role" "api" {
  name                 = local.role_name
  assume_role_policy   = data.aws_iam_policy_document.assume.json
  permissions_boundary = var.permissions_boundary_arn
  tags                 = local.tags
}

data "aws_iam_policy_document" "api" {
  statement {
    sid = "JobsTable"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
    ]
    resources = [var.jobs_table_arn]
  }

  dynamic "statement" {
    for_each = var.ocr_jobs_table_arn != "" ? [1] : []

    content {
      sid = "OcrJobsTable"
      actions = [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
      ]
      resources = [var.ocr_jobs_table_arn]
    }
  }

  statement {
    sid       = "UploadPresign"
    actions   = ["s3:PutObject"]
    resources = ["${var.uploads_bucket_arn}/uploads/*"]
  }

  dynamic "statement" {
    for_each = var.ocr_jobs_table_arn != "" ? [1] : []

    content {
      sid       = "OcrUploadPresign"
      actions   = ["s3:PutObject"]
      resources = ["${var.uploads_bucket_arn}/ocr/uploads/*"]
    }
  }

  dynamic "statement" {
    for_each = var.ocr_jobs_table_arn != "" ? [1] : []

    content {
      sid       = "OcrOutputRead"
      actions   = ["s3:GetObject"]
      resources = ["${var.outputs_bucket_arn}/outputs/ocr/*"]
    }
  }

  statement {
    sid       = "Secrets"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/${var.project_name}/${var.environment}/*"]
  }

  statement {
    sid = "Logs"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents",
    ]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "${var.project_name}-api"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "random_password" "job_token" {
  length  = 64
  special = false
  upper   = true
  lower   = true
  numeric = true
}

resource "aws_ssm_parameter" "job_token_secret" {
  name        = "/${var.project_name}/${var.environment}/job-token/secret"
  description = "HMAC secret for job-scoped access tokens"
  type        = "SecureString"
  value       = random_password.job_token.result
  tags        = local.tags
}

resource "aws_lambda_function" "api" {
  function_name                  = local.function_name
  description                    = "imgopt FastAPI behind CloudFront OAC"
  role                           = aws_iam_role.api.arn
  runtime                        = var.python_runtime
  handler                        = "run.sh"
  architectures                  = ["arm64"]
  filename                       = var.artifact_path
  source_code_hash               = filebase64sha256(var.artifact_path)
  memory_size                    = 512
  timeout                        = 10
  reserved_concurrent_executions = var.reserved_concurrency
  layers                         = [var.lwa_layer_arn]
  tags                           = local.tags

  environment {
    variables = merge(
      {
        PORT                          = "8080"
        AWS_LAMBDA_EXEC_WRAPPER       = "/opt/bootstrap"
        AWS_LWA_READINESS_CHECK_PATH  = "/healthz"
        IMGOPT_APP_PROFILE            = "aws"
        IMGOPT_AWS_REGION             = var.region
        IMGOPT_JOBS_TABLE             = var.jobs_table_name
        IMGOPT_UPLOADS_BUCKET         = var.uploads_bucket_name
        IMGOPT_OUTPUTS_BUCKET         = var.outputs_bucket_name
        IMGOPT_CLOUDFRONT_DOMAIN      = var.domain_name
        IMGOPT_CLOUDFRONT_KEY_PAIR_ID = var.key_pair_id
        IMGOPT_CLOUDFRONT_KEY_PARAM   = var.cloudfront_key_param
        IMGOPT_TURNSTILE_SECRET_PARAM = var.turnstile_secret_param
        IMGOPT_TURNSTILE_HOSTNAME     = var.domain_name
        IMGOPT_ORIGIN_SECRET_PARAM    = var.origin_secret_param
        IMGOPT_JOB_TOKEN_SECRET_PARAM = aws_ssm_parameter.job_token_secret.name
        IMGOPT_OPENAPI_DOCS           = "false"
        IMGOPT_PUBLIC_BASE_URL        = "https://${var.domain_name}"
        IMGOPT_MAX_UPLOAD_BYTES       = tostring(var.max_upload_bytes)
        IMGOPT_MAX_PIXELS             = tostring(var.max_pixels)
        IMGOPT_MAX_SIDE               = tostring(var.max_side)
        IMGOPT_RATE_LIMIT_PER_HOUR    = tostring(var.rate_limit_per_hour)
        IMGOPT_LOG_LEVEL              = var.log_level
      },
      var.ocr_jobs_table_name != "" ? { IMGOPT_OCR_JOBS_TABLE = var.ocr_jobs_table_name } : {},
    )
  }

  logging_config {
    log_format = "JSON"
    log_group  = aws_cloudwatch_log_group.api.name
  }

  depends_on = [aws_cloudwatch_log_group.api]
}

resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "AWS_IAM"
  invoke_mode        = "BUFFERED"
}
