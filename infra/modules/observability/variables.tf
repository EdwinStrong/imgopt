variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "region" {
  type = string
}

variable "api_function_name" {
  type = string
}

variable "worker_function_name" {
  type = string
}

variable "ocr_function_name" {
  type    = string
  default = ""
}

variable "ocr_dlq_name" {
  type    = string
  default = ""
}

variable "queue_name" {
  type = string
}

variable "dlq_name" {
  type = string
}

variable "distribution_id" {
  type = string
}

variable "alert_email" {
  type    = string
  default = ""
}

variable "tags" {
  type    = map(string)
  default = {}
}
