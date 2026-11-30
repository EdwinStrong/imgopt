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
