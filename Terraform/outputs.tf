output "region" {
  value = var.region
}

output "app_url" {
  description = "Open this in the browser."
  value       = "https://${aws_cloudfront_distribution.app.domain_name}"
}

output "ecr_repository_url" {
  value = aws_ecr_repository.backend.repository_url
}

output "backend_function" {
  value = aws_lambda_function.backend.function_name
}

output "backend_logs" {
  value = aws_cloudwatch_log_group.backend.name
}

output "frontend_bucket" {
  value = aws_s3_bucket.frontend.bucket
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.app.id
}

output "database_endpoint" {
  value = aws_rds_cluster.main.endpoint
}

output "langfuse_url" {
  value = var.enable_langfuse ? "https://${aws_cloudfront_distribution.langfuse[0].domain_name}" : ""
}

output "langfuse_instance_id" {
  value = var.enable_langfuse ? aws_instance.langfuse[0].id : ""
}

output "langfuse_switch_parameter" {
  value = var.enable_langfuse ? aws_ssm_parameter.langfuse_switch[0].name : ""
}

output "langfuse_admin_email" {
  value = var.enable_langfuse ? var.langfuse_admin_email : ""
}

output "langfuse_admin_password" {
  description = "terraform output -raw langfuse_admin_password"
  value       = var.enable_langfuse ? random_password.langfuse["admin"].result : ""
  sensitive   = true
}
