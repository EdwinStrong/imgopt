output "public_key_id" {
  description = "CloudFront key pair id used as Key-Pair-Id in signed URLs."
  value       = aws_cloudfront_public_key.signing.id
}

output "key_group_id" {
  value = aws_cloudfront_key_group.signing.id
}
