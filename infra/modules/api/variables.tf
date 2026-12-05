variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "region" {
  type = string
}

variable "domain_name" {
  type = string
}

variable "artifact_path" {
  type = string
}

variable "lwa_layer_arn" {
  type = string
}

variable "python_runtime" {
  type    = string
  default = "python3.14"
}

variable "jobs_table_name" {
  type = string
}

variable "jobs_table_arn" {
  type = string
}

variable "ocr_jobs_table_name" {
  type    = string
  default = ""
}

variable "ocr_jobs_table_arn" {
  type    = string
  default = ""
}

variable "uploads_bucket_name" {
  type = string
}

variable "uploads_bucket_arn" {
  type = string
}

variable "outputs_bucket_name" {
  type = string
}

variable "outputs_bucket_arn" {
  type = string
}

variable "key_pair_id" {
  type = string
}

variable "cloudfront_key_param" {
  type = string
}

variable "turnstile_secret_param" {
  type = string
}

variable "origin_secret_param" {
  type = string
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

variable "log_level" {
  type    = string
  default = "INFO"
}

variable "permissions_boundary_arn" {
  description = "Permissions boundary attached to the API execution role."
  type        = string
}

variable "reserved_concurrency" {
  description = "Reserved concurrent executions. -1 keeps the function in the unreserved pool, required while the account limit is 10."
  type        = number
  default     = -1
}

variable "tags" {
  type    = map(string)
  default = {}
}
