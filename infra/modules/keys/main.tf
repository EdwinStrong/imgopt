locals {
  key_path = var.public_key_path != null ? var.public_key_path : "${path.module}/../edge/keys/cloudfront_public.pem"
}

resource "aws_cloudfront_public_key" "signing" {
  name        = "${var.project_name}-signing-${var.environment}"
  comment     = "imgopt signed downloads"
  encoded_key = file(local.key_path)
}

resource "aws_cloudfront_key_group" "signing" {
  name  = "${var.project_name}-signing-${var.environment}"
  items = [aws_cloudfront_public_key.signing.id]
}
