locals {
  worker_artifact_path = (
    var.worker_artifact_path != null
    ? var.worker_artifact_path
    : "${path.module}/../../build/worker.zip"
  )
  cloudfront_public_key_path = (
    var.cloudfront_public_key_path != null
    ? var.cloudfront_public_key_path
    : "${path.module}/../../.local/keys/public.pem"
  )
  tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

module "jobs" {
  source = "../modules/jobs"

  project_name         = var.project_name
  environment          = var.environment
  uploads_cors_origins = ["http://localhost:8080"]
  force_destroy        = true
  tags                 = local.tags
}

module "keys" {
  source = "../modules/keys"

  project_name    = var.project_name
  environment     = var.environment
  public_key_path = local.cloudfront_public_key_path
  tags            = local.tags
}

module "worker" {
  source = "../modules/worker"

  project_name        = var.project_name
  environment         = var.environment
  region              = var.aws_region
  artifact_path       = local.worker_artifact_path
  architecture        = "x86_64"
  jobs_table_name     = module.jobs.jobs_table_name
  jobs_table_arn      = module.jobs.jobs_table_arn
  uploads_bucket_name = module.jobs.uploads_bucket_name
  uploads_bucket_arn  = module.jobs.uploads_bucket_arn
  outputs_bucket_name = module.jobs.outputs_bucket_name
  outputs_bucket_arn  = module.jobs.outputs_bucket_arn
  queue_arn           = module.jobs.queue_arn
  max_upload_bytes    = var.max_upload_bytes
  max_pixels          = var.max_pixels
  max_side            = var.max_side
  tags                = local.tags

  extra_environment = {
    AWS_ENDPOINT_URL          = "http://floci:4566"
    AWS_REGION                = "us-east-1"
    AWS_DEFAULT_REGION        = "us-east-1"
    AWS_ACCESS_KEY_ID         = "floci"
    AWS_SECRET_ACCESS_KEY     = "floci"
    AWS_EC2_METADATA_DISABLED = "true"
  }
}
