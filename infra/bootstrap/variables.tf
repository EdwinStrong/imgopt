variable "aws_region" {
  description = "Region for the state bucket and OIDC roles."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Short resource prefix."
  type        = string
  default     = "imgopt"
}

variable "github_owner" {
  description = "GitHub user or organisation that owns the repository."
  type        = string
}

variable "github_repo" {
  description = "GitHub repository name."
  type        = string
}

variable "github_owner_id" {
  description = "Immutable numeric GitHub owner ID. Repositories created after 2026-07-15 receive sub claims in the owner@id/repo@id form."
  type        = string
  default     = null

  validation {
    condition     = var.github_owner_id == null || can(regex("^[0-9]+$", var.github_owner_id))
    error_message = "github_owner_id must be the numeric GitHub owner ID, for example 133976942."
  }
}

variable "github_repo_id" {
  description = "Immutable numeric GitHub repository ID. Must be set together with github_owner_id."
  type        = string
  default     = null

  validation {
    condition     = var.github_repo_id == null || can(regex("^[0-9]+$", var.github_repo_id))
    error_message = "github_repo_id must be the numeric GitHub repository ID, for example 1479515269."
  }
}

variable "create_oidc_provider" {
  description = "Create the GitHub OIDC provider. Set false when the account already has one."
  type        = bool
  default     = true
}

variable "budget_alert_email" {
  description = "Email for the 5 USD monthly budget alerts. Empty disables the budget."
  type        = string
  default     = ""
}

variable "budget_limit_usd" {
  description = "Monthly budget ceiling."
  type        = string
  default     = "5"
}
