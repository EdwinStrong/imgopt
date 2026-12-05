locals {
  tags = merge(var.tags, {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  })
}

resource "aws_acm_certificate" "this" {
  domain_name       = var.domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }

  tags = local.tags
}

resource "cloudflare_dns_record" "validation" {
  for_each = {
    for option in aws_acm_certificate.this.domain_validation_options : option.domain_name => option
  }

  zone_id = var.cloudflare_zone_id
  name    = trimsuffix(each.value.resource_record_name, ".")
  content = trimsuffix(each.value.resource_record_value, ".")
  type    = each.value.resource_record_type
  ttl     = 60
  proxied = false
  comment = "ACM validation for ${var.domain_name}"
}

resource "aws_acm_certificate_validation" "this" {
  certificate_arn         = aws_acm_certificate.this.arn
  validation_record_fqdns = [for record in cloudflare_dns_record.validation : record.name]
}

resource "cloudflare_zone_setting" "ssl" {
  count = var.manage_zone_settings ? 1 : 0

  zone_id    = var.cloudflare_zone_id
  setting_id = "ssl"
  value      = "strict"
}

resource "cloudflare_zone_setting" "always_use_https" {
  count = var.manage_zone_settings ? 1 : 0

  zone_id    = var.cloudflare_zone_id
  setting_id = "always_use_https"
  value      = "on"
}

resource "cloudflare_zone_setting" "min_tls_version" {
  count = var.manage_zone_settings ? 1 : 0

  zone_id    = var.cloudflare_zone_id
  setting_id = "min_tls_version"
  value      = "1.2"
}

resource "cloudflare_zone_setting" "tls_1_3" {
  count = var.manage_zone_settings ? 1 : 0

  zone_id    = var.cloudflare_zone_id
  setting_id = "tls_1_3"
  value      = "on"
}

resource "cloudflare_turnstile_widget" "this" {
  count = var.turnstile_manage ? 1 : 0

  account_id = var.cloudflare_account_id
  name       = "${var.project_name}-${var.environment}"
  domains    = distinct(concat([var.domain_name], var.turnstile_domains))
  mode       = "managed"
}

resource "aws_ssm_parameter" "turnstile_secret" {
  count = var.turnstile_manage ? 1 : 0

  name        = "/${var.project_name}/${var.environment}/turnstile/secret"
  description = "Turnstile secret for ${var.domain_name}"
  type        = "SecureString"
  value       = cloudflare_turnstile_widget.this[0].secret
  tags        = local.tags
}

resource "random_password" "origin_secret" {
  length  = 64
  special = false
  upper   = true
  lower   = true
  numeric = true
}

resource "aws_ssm_parameter" "origin_secret" {
  name        = "/${var.project_name}/${var.environment}/origin/secret"
  description = "Shared Cloudflare-to-CloudFront origin secret for ${var.domain_name}"
  type        = "SecureString"
  value       = random_password.origin_secret.result
  tags        = local.tags
}

# CloudFront accepts this header only from requests that passed through the
# imgopt hostname. Direct CloudFront access has no secret and is rejected by
# the origin_auth CloudFront Function and the API middleware.
resource "cloudflare_ruleset" "origin_auth" {
  zone_id     = var.cloudflare_zone_id
  name        = "${var.project_name}-${var.environment} origin auth"
  description = "Add the CloudFront origin secret to imgopt API requests"
  kind        = "zone"
  phase       = "http_request_late_transform"

  rules = [
    {
      ref         = "origin_auth"
      description = "Add the CloudFront origin secret"
      enabled     = true
      expression  = "(http.host eq \"${var.domain_name}\" and starts_with(http.request.uri.path, \"/api/\"))"
      action      = "rewrite"

      action_parameters = {
        headers = {
          "X-Imgopt-Origin-Auth" = {
            operation = "set"
            value     = random_password.origin_secret.result
          }
        }
      }
    }
  ]
}

# The Free plan allows one rule, a 10 s counting window, a 10 s mitigation
# timeout, and path-only expressions. This edge rule stops bursts on every API
# path, including status polling and OCR uploads; the fine-grained per-hour
# creation limit lives in the application.
resource "cloudflare_ruleset" "upload_rate_limit" {
  count = var.rate_limit_enabled ? 1 : 0

  zone_id     = var.cloudflare_zone_id
  name        = "${var.project_name}-${var.environment} api rate limit"
  description = "Rate limit every /api/* path per IP on the Free plan"
  kind        = "zone"
  phase       = "http_ratelimit"

  rules = [
    {
      action      = "block"
      description = "/api/* per IP"
      enabled     = true
      expression  = "starts_with(http.request.uri.path, \"/api/\")"

      action_parameters = {
        response = {
          status_code  = 429
          content_type = "application/json"
          content      = jsonencode({ code = "rate_limited", title = "Too many requests" })
        }
      }

      ratelimit = {
        characteristics     = ["ip.src", "cf.colo.id"]
        period              = var.rate_limit_period_seconds
        requests_per_period = var.rate_limit_requests
        mitigation_timeout  = var.rate_limit_mitigation_seconds
      }
    }
  ]
}
