output "certificate_arn" {
  value = aws_acm_certificate_validation.this.certificate_arn
}

output "turnstile_site_key" {
  value = var.turnstile_manage ? cloudflare_turnstile_widget.this[0].sitekey : null
}

output "turnstile_secret_parameter_name" {
  value = var.turnstile_manage ? aws_ssm_parameter.turnstile_secret[0].name : "/${var.project_name}/${var.environment}/turnstile/secret"
}

output "rate_limit_rule_id" {
  value = var.rate_limit_enabled ? cloudflare_ruleset.upload_rate_limit[0].id : null
}

output "origin_secret" {
  value     = random_password.origin_secret.result
  sensitive = true
}

output "origin_secret_parameter_name" {
  value = aws_ssm_parameter.origin_secret.name
}
