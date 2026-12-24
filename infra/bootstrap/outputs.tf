output "deploy_role_arn" {
  description = "Save as the GitHub repository variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.github_deploy.arn
}

output "aws_region" {
  description = "Save as the GitHub repository variable AWS_REGION."
  value       = var.aws_region
}

output "state_bucket" {
  description = "Used by the phase 2 backend configuration."
  value       = aws_s3_bucket.state.bucket
}

output "expected_github_subject" {
  description = "Compare with the token subject if the connection check is refused."
  value       = local.github_subject
}
