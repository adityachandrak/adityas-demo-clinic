output "site_url" {
  value = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "site_bucket" {
  description = "Must answer 403 when opened directly."
  value       = aws_s3_bucket.site.id
}

output "distribution_id" {
  value = aws_cloudfront_distribution.site.id
}

output "api_direct_url" {
  description = "Must answer 403 when opened directly."
  value       = aws_lambda_function_url.api.function_url
}

output "user_pool_id" {
  value = aws_cognito_user_pool.clinic.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "members_client_id" {
  description = "Useless without the secret; check-security.sh proves it."
  value       = aws_cognito_user_pool_client.members.id
}

output "members_pool_id" {
  value = aws_cognito_user_pool.members.id
}

output "reset_function" {
  value = aws_lambda_function.reset.function_name
}

output "table_name" {
  value = aws_dynamodb_table.clinic.name
}
