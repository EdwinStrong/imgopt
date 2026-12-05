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
  default = "prod"
}

variable "domain_name" {
  type    = string
  default = "img.edwinpacheco.me"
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
  description = "Create a Turnstile widget and its SSM secret for this environment."
  type        = bool
  default     = true
}

variable "manage_zone_settings" {
  description = "Keep false: edwinpacheco.me is a shared zone and dev currently owns the zone-wide SSL/TLS settings."
  type        = bool
  default     = false
}

# Dev owns the single Free-plan rate-limit rule for the shared zone. The rule
# is zone-wide, so it also covers the prod hostname; do not enable a second
# owner here or Terraform states will fight over the same ruleset.
variable "rate_limit_enabled" {
  type    = bool
  default = false
}

variable "rate_limit_requests" {
  type    = number
  default = 30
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
