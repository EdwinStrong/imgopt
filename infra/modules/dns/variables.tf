variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "domain_name" {
  description = "Public hostname, without scheme."
  type        = string
}

variable "cloudflare_account_id" {
  type = string
}

variable "cloudflare_zone_id" {
  type = string
}

variable "turnstile_manage" {
  description = "Create the Turnstile widget and its SSM secret with Terraform."
  type        = bool
  default     = true
}

variable "turnstile_domains" {
  description = "Extra hostnames embedded in the Turnstile widget. Keep empty for deployed environments; local development uses Cloudflare's test sitekey."
  type        = list(string)
  default     = []
}

variable "manage_zone_settings" {
  description = "Set SSL/TLS zone settings with Terraform. Disable if the zone is managed elsewhere."
  type        = bool
  default     = true
}

variable "rate_limit_enabled" {
  type    = bool
  default = true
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

variable "tags" {
  type    = map(string)
  default = {}
}
