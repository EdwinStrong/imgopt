variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "artifact_path" {
  type = string
}

variable "ocr_jobs_table_name" {
  type = string
}

variable "ocr_jobs_table_arn" {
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

variable "permissions_boundary_arn" {
  description = "Permissions boundary attached to the OCR execution role."
  type        = string
}

variable "memory_size" {
  description = "Lambda memory in MB. 8,846 MB is the measured 5-vCPU tier."
  type        = number
  default     = 8846

  validation {
    condition     = var.memory_size >= 128 && var.memory_size <= 10240
    error_message = "memory_size must be between 128 and 10240 MB."
  }
}

variable "timeout" {
  description = "Lambda timeout in seconds. The pipeline is measured with 900 s."
  type        = number
  default     = 900

  validation {
    condition     = var.timeout >= 1 && var.timeout <= 900
    error_message = "timeout must be between 1 and 900 seconds."
  }
}

variable "workers" {
  description = "In-process OCR page workers."
  type        = number
  default     = 5

  validation {
    condition     = var.workers >= 1 && var.workers <= 16
    error_message = "workers must be between 1 and 16."
  }
}

variable "reserved_concurrency" {
  description = "Reserved concurrent executions. -1 keeps the function in the unreserved pool; the dev account limit is 10."
  type        = number
  default     = -1
}

variable "tags" {
  type    = map(string)
  default = {}
}
