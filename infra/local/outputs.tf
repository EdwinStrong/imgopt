output "jobs_table_name" {
  value = module.jobs.jobs_table_name
}

output "uploads_bucket_name" {
  value = module.jobs.uploads_bucket_name
}

output "outputs_bucket_name" {
  value = module.jobs.outputs_bucket_name
}

output "queue_name" {
  value = "imgopt-jobs-${var.environment}"
}

output "queue_arn" {
  value = module.jobs.queue_arn
}

output "worker_function_name" {
  value = module.worker.function_name
}

output "worker_function_arn" {
  value = module.worker.function_arn
}

output "cloudfront_public_key_id" {
  value = module.keys.public_key_id
}

output "cloudfront_key_group_id" {
  value = module.keys.key_group_id
}
