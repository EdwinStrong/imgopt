data "aws_caller_identity" "current" {}

locals {
  tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  }

  permissions_boundary_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project_name}-deploy-boundary"
}

module "jobs" {
  source = "../../modules/jobs"

  project_name         = var.project_name
  environment          = var.environment
  uploads_cors_origins = ["https://${var.domain_name}", "http://localhost:4321"]
  enable_ocr           = true
  tags                 = local.tags
}

module "site" {
  source = "../../modules/site"

  project_name = var.project_name
  environment  = var.environment
  tags         = local.tags
}

module "keys" {
  source = "../../modules/keys"

  project_name    = var.project_name
  environment     = var.environment
  public_key_path = var.cloudfront_public_key_path
  tags            = local.tags
}

module "dns" {
  source = "../../modules/dns"

  project_name                  = var.project_name
  environment                   = var.environment
  domain_name                   = var.domain_name
  cloudflare_account_id         = var.cloudflare_account_id
  cloudflare_zone_id            = var.cloudflare_zone_id
  turnstile_manage              = var.turnstile_manage
  manage_zone_settings          = var.manage_zone_settings
  rate_limit_enabled            = var.rate_limit_enabled
  rate_limit_requests           = var.rate_limit_requests
  rate_limit_period_seconds     = var.rate_limit_period_seconds
  rate_limit_mitigation_seconds = var.rate_limit_mitigation_seconds
  tags                          = local.tags
}

module "api" {
  source = "../../modules/api"

  project_name             = var.project_name
  environment              = var.environment
  region                   = var.aws_region
  domain_name              = var.domain_name
  artifact_path            = var.api_artifact_path
  lwa_layer_arn            = var.lwa_layer_arn
  python_runtime           = var.python_runtime
  jobs_table_name          = module.jobs.jobs_table_name
  jobs_table_arn           = module.jobs.jobs_table_arn
  ocr_jobs_table_name      = module.jobs.ocr_jobs_table_name
  ocr_jobs_table_arn       = module.jobs.ocr_jobs_table_arn
  uploads_bucket_name      = module.jobs.uploads_bucket_name
  uploads_bucket_arn       = module.jobs.uploads_bucket_arn
  outputs_bucket_name      = module.jobs.outputs_bucket_name
  outputs_bucket_arn       = module.jobs.outputs_bucket_arn
  key_pair_id              = module.keys.public_key_id
  cloudfront_key_param     = "/imgopt/${var.environment}/cloudfront/private_key"
  turnstile_secret_param   = module.dns.turnstile_secret_parameter_name
  origin_secret_param      = module.dns.origin_secret_parameter_name
  max_upload_bytes         = var.max_upload_bytes
  max_pixels               = var.max_pixels
  max_side                 = var.max_side
  rate_limit_per_hour      = var.rate_limit_per_hour
  permissions_boundary_arn = local.permissions_boundary_arn
  tags                     = local.tags

  depends_on = [module.dns]
}

module "worker" {
  source = "../../modules/worker"

  project_name             = var.project_name
  environment              = var.environment
  region                   = var.aws_region
  artifact_path            = var.worker_artifact_path
  jobs_table_name          = module.jobs.jobs_table_name
  jobs_table_arn           = module.jobs.jobs_table_arn
  uploads_bucket_name      = module.jobs.uploads_bucket_name
  uploads_bucket_arn       = module.jobs.uploads_bucket_arn
  outputs_bucket_name      = module.jobs.outputs_bucket_name
  outputs_bucket_arn       = module.jobs.outputs_bucket_arn
  queue_arn                = module.jobs.queue_arn
  max_upload_bytes         = var.max_upload_bytes
  max_pixels               = var.max_pixels
  max_side                 = var.max_side
  permissions_boundary_arn = local.permissions_boundary_arn
  tags                     = local.tags
}

module "ocr" {
  source = "../../modules/ocr"

  project_name             = var.project_name
  environment              = var.environment
  artifact_path            = var.ocr_artifact_path
  ocr_jobs_table_name      = module.jobs.ocr_jobs_table_name
  ocr_jobs_table_arn       = module.jobs.ocr_jobs_table_arn
  uploads_bucket_name      = module.jobs.uploads_bucket_name
  uploads_bucket_arn       = module.jobs.uploads_bucket_arn
  outputs_bucket_name      = module.jobs.outputs_bucket_name
  outputs_bucket_arn       = module.jobs.outputs_bucket_arn
  queue_arn                = module.jobs.ocr_queue_arn
  permissions_boundary_arn = local.permissions_boundary_arn
  # The dev account is capped at 3,008 MB and 10 concurrent executions; five
  # workers need the 8,846 MB tier and reserving 5 would leave the unreserved
  # pool below its minimum of 10. Raise the AWS quotas before matching prod.
  memory_size          = 3008
  workers              = 2
  reserved_concurrency = -1
  tags                 = local.tags
}

module "edge" {
  source = "../../modules/edge"

  project_name                        = var.project_name
  environment                         = var.environment
  domain_name                         = var.domain_name
  site_bucket_id                      = module.site.bucket_name
  site_bucket_arn                     = module.site.bucket_arn
  site_bucket_regional_domain_name    = module.site.bucket_regional_domain_name
  outputs_bucket_id                   = module.jobs.outputs_bucket_name
  outputs_bucket_arn                  = module.jobs.outputs_bucket_arn
  outputs_bucket_regional_domain_name = module.jobs.outputs_bucket_regional_domain_name
  api_function_name                   = module.api.function_name
  api_function_arn                    = module.api.function_arn
  api_function_url                    = module.api.function_url
  certificate_arn                     = module.dns.certificate_arn
  key_group_id                        = module.keys.key_group_id
  origin_secret                       = module.dns.origin_secret
  tags                                = local.tags
}

module "observability" {
  source = "../../modules/observability"

  project_name         = var.project_name
  environment          = var.environment
  region               = var.aws_region
  api_function_name    = module.api.function_name
  worker_function_name = module.worker.function_name
  ocr_function_name    = module.ocr.function_name
  ocr_dlq_name         = module.jobs.ocr_dlq_name
  queue_name           = "${var.project_name}-jobs-${var.environment}"
  dlq_name             = "${var.project_name}-jobs-dlq-${var.environment}"
  distribution_id      = module.edge.distribution_id
  alert_email          = var.alert_email
  tags                 = local.tags
}

resource "cloudflare_dns_record" "app" {
  zone_id = var.cloudflare_zone_id
  name    = var.domain_name
  type    = "CNAME"
  content = module.edge.distribution_domain_name
  ttl     = 1
  proxied = true
  comment = "imgopt ${var.environment}"
}
