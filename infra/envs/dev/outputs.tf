output "site_bucket" {
  value = module.site.bucket_name
}

output "distribution_id" {
  value = module.edge.distribution_id
}

output "distribution_domain_name" {
  value = module.edge.distribution_domain_name
}

output "api_function_url" {
  value = module.api.function_url
}

output "api_function_name" {
  value = module.api.function_name
}

output "worker_function_name" {
  value = module.worker.function_name
}

output "ocr_function_name" {
  value = module.ocr.function_name
}

output "cloudfront_key_pair_id" {
  value = module.keys.public_key_id
}

output "turnstile_site_key" {
  value = module.dns.turnstile_site_key
}

output "dashboard_name" {
  value = module.observability.dashboard_name
}

output "jobs_table" {
  value = module.jobs.jobs_table_name
}

output "uploads_bucket" {
  value = module.jobs.uploads_bucket_name
}

output "outputs_bucket" {
  value = module.jobs.outputs_bucket_name
}
