variable "project_name" {
  type    = string
  default = "imgopt"
}

variable "environment" {
  type    = string
  default = "local"
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "worker_artifact_path" {
  description = "Path to build/worker.zip. Defaults to the repository build directory."
  type        = string
  default     = null
}

variable "cloudfront_public_key_path" {
  description = "Public key used by the local CloudFront key group."
  type        = string
  default     = null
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
