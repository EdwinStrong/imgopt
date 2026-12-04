variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "region" {
  type = string
}

variable "artifact_path" {
  type = string
}

variable "architecture" {
  description = "Lambda instruction set architecture."
  type        = string
  default     = "arm64"

  validation {
    condition     = contains(["arm64", "x86_64"], var.architecture)
    error_message = "architecture must be arm64 or x86_64."
  }
}

variable "extra_environment" {
  description = "Additional Lambda environment variables, merged last."
  type        = map(string)
  default     = {}
}

variable "jobs_table_name" {
  type = string
}

variable "jobs_table_arn" {
  type = string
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

variable "queue_arn" {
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

variable "permissions_boundary_arn" {
  description = "Permissions boundary attached to the worker execution role."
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
