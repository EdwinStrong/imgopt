variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "domain_name" {
  type = string
}

variable "site_bucket_id" {
  type = string
}

variable "site_bucket_arn" {
  type = string
}

variable "site_bucket_regional_domain_name" {
  type = string
}

variable "outputs_bucket_id" {
  type = string
}

variable "outputs_bucket_arn" {
  type = string
}

variable "outputs_bucket_regional_domain_name" {
  type = string
}

variable "api_function_name" {
  type = string
}

variable "api_function_arn" {
  type = string
}

variable "api_function_url" {
  type = string
}

variable "origin_secret" {
  description = "Shared secret that Cloudflare injects and CloudFront validates."
  type        = string
  sensitive   = true
}

variable "certificate_arn" {
  type = string
}

variable "key_group_id" {
  type = string
}

variable "tags" {
  type    = map(string)
  default = {}
}
