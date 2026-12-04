variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "imgopt"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "domain_name" {
  type    = string
  default = "imgopt-dev.edwinpacheco.me"
}

variable "zone_name" {
  type    = string
  default = "edwinpacheco.me"
}

variable "cloudflare_account_id" {
  type      = string
  sensitive = true
}

variable "cloudflare_zone_id" {
  type      = string
  sensitive = true
}

variable "api_artifact_path" {
  type    = string
  default = "../../../build/api.zip"
}

variable "worker_artifact_path" {
  type    = string
  default = "../../../build/worker.zip"
}

variable "ocr_artifact_path" {
  type    = string
  default = "../../../build/ocr.zip"
}

variable "lwa_layer_arn" {
  type    = string
  default = "arn:aws:lambda:us-east-1:753240598075:layer:LambdaAdapterLayerArm64:30"
}

variable "python_runtime" {
  type    = string
  default = "python3.14"
}

variable "cloudfront_public_key_path" {
  type    = string
  default = null
}

variable "turnstile_manage" {
  type    = bool
  default = true
}

variable "manage_zone_settings" {
  description = "Set the zone-wide SSL/TLS settings with Terraform. Enabled for dev after verifying every hostname in the shared zone uses a CloudFront origin with a valid ACM certificate."
  type        = bool
  default     = true
}

variable "rate_limit_enabled" {
  description = "Enable the zone's Cloudflare upload rate-limit rule so dev mirrors prod. The Free plan allows one rule per zone."
  type        = bool
  default     = true
}

variable "rate_limit_requests" {
  type    = number
  default = 10
}

variable "rate_limit_period_seconds" {
  type    = number
  default = 10
}

variable "rate_limit_mitigation_seconds" {
  type    = number
  default = 10
}

variable "alert_email" {
  type    = string
  default = ""
}

variable "max_upload_bytes" {
  type    = number
  default = 26214400
}

variable "max_pixels" {
  type    = number
  default = 40000000
}

variable "max_side" {
  type    = number
  default = 12000
}

variable "rate_limit_per_hour" {
  type    = number
  default = 20
}
