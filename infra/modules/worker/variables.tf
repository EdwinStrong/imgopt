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

variable "tags" {
  type    = map(string)
  default = {}
}
