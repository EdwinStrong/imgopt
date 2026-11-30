output "state_bucket" {
  description = "Bucket for the Terraform remote state."
  value       = aws_s3_bucket.state.bucket
}

output "deploy_role_dev" {
  description = "AWS role assumed by the dev workflow."
  value       = aws_iam_role.dev.arn
}

output "deploy_role_prod" {
  description = "AWS role assumed by the production workflow."
  value       = aws_iam_role.prod.arn
}

output "oidc_provider_arn" {
  description = "GitHub OIDC provider ARN."
  value       = local.oidc_arn
}
