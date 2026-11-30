variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "uploads_cors_origins" {
  description = "Origins allowed to POST directly to the uploads bucket."
  type        = list(string)
}

variable "tags" {
  type    = map(string)
  default = {}
}
