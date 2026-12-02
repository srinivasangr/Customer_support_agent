output "app_url" {
  description = "Open this in the browser."
  value       = local.app_origin
}

output "region" {
  value = var.region
}

output "ecr_repository_url" {
  value = aws_ecr_repository.backend.repository_url
}

output "frontend_bucket" {
  value = aws_s3_bucket.frontend.bucket
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.app.id
}

output "ecs_cluster" {
  value = aws_ecs_cluster.main.name
}

output "ecs_service" {
  value = aws_ecs_service.backend.name
}

output "backend_logs" {
  value = aws_cloudwatch_log_group.backend.name
}

output "langfuse_url" {
  value = var.enable_langfuse ? "http://${aws_eip.langfuse[0].public_ip}:3000" : null
}

output "langfuse_instance_id" {
  value = var.enable_langfuse ? aws_instance.langfuse[0].id : ""
}

output "langfuse_admin_email" {
  value = var.enable_langfuse ? var.langfuse_admin_email : null
}

output "langfuse_admin_password" {
  description = "terraform output -raw langfuse_admin_password"
  value       = var.enable_langfuse ? random_password.langfuse["admin"].result : null
  sensitive   = true
}
