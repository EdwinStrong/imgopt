variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "public_key_path" {
  description = "PEM public key used for CloudFront signed URLs."
  type        = string
  default     = null
}

variable "tags" {
  type    = map(string)
  default = {}
}
