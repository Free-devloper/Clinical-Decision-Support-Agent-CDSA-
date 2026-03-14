output "backend_url" {
  value = aws_lb.backend.dns_name
}

output "reports_bucket" {
  value = aws_s3_bucket.reports.bucket
}

output "frontend_bucket" {
  value = aws_s3_bucket.frontend.bucket
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.clinicians.id
}

output "opensearch_endpoint" {
  value = aws_opensearch_domain.medical_literature.endpoint
}
