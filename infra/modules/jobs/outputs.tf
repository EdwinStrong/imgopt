output "jobs_table_name" {
  value = aws_dynamodb_table.jobs.name
}

output "ocr_jobs_table_name" {
  value = try(aws_dynamodb_table.ocr_jobs[0].name, "")
}

output "ocr_jobs_table_arn" {
  value = try(aws_dynamodb_table.ocr_jobs[0].arn, "")
}

output "jobs_table_arn" {
  value = aws_dynamodb_table.jobs.arn
}

output "uploads_bucket_name" {
  value = aws_s3_bucket.uploads.bucket
}

output "uploads_bucket_arn" {
  value = aws_s3_bucket.uploads.arn
}

output "outputs_bucket_name" {
  value = aws_s3_bucket.outputs.bucket
}

output "outputs_bucket_arn" {
  value = aws_s3_bucket.outputs.arn
}

output "outputs_bucket_regional_domain_name" {
  value = aws_s3_bucket.outputs.bucket_regional_domain_name
}

output "queue_arn" {
  value = aws_sqs_queue.jobs.arn
}

output "queue_url" {
  value = aws_sqs_queue.jobs.id
}

output "dlq_arn" {
  value = aws_sqs_queue.dlq.arn
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.id
}

output "dlq_name" {
  value = aws_sqs_queue.dlq.name
}

output "ocr_queue_arn" {
  value = try(aws_sqs_queue.ocr[0].arn, "")
}

output "ocr_queue_url" {
  value = try(aws_sqs_queue.ocr[0].id, "")
}

output "ocr_dlq_arn" {
  value = try(aws_sqs_queue.ocr_dlq[0].arn, "")
}

output "ocr_dlq_url" {
  value = try(aws_sqs_queue.ocr_dlq[0].id, "")
}

output "ocr_dlq_name" {
  value = try(aws_sqs_queue.ocr_dlq[0].name, "")
}
