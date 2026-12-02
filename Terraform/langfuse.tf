# Self-hosted Langfuse on one EC2 machine with Docker Compose (the same stack as local development), run only
# when needed: `langfuse.ps1 on` starts it and tells the backend to send traces; `langfuse.ps1 off` stops it.
# It is reached through its own CloudFront distribution, so the UI and the trace upload use HTTPS, and the
# machine itself accepts traffic from CloudFront only. Shell access is through SSM Session Manager.

resource "random_password" "langfuse" {
  for_each = var.enable_langfuse ? toset(["db", "salt", "nextauth", "clickhouse", "minio", "redis", "admin"]) : toset([])
  length   = 32
  special  = false
}

resource "random_id" "langfuse" {
  for_each    = var.enable_langfuse ? toset(["encryption", "public_key", "secret_key"]) : toset([])
  byte_length = 32
}

locals {
  langfuse_public_key = var.enable_langfuse ? "pk-lf-${random_id.langfuse["public_key"].hex}" : ""
  langfuse_secret_key = var.enable_langfuse ? "sk-lf-${random_id.langfuse["secret_key"].hex}" : ""
}

# "on" or "off". The backend checks it (cached for a minute) before sending traces.
resource "aws_ssm_parameter" "langfuse_switch" {
  count = var.enable_langfuse ? 1 : 0
  name  = "/${var.project}/langfuse"
  type  = "String"
  value = "on"
  lifecycle {
    ignore_changes = [value] # changed by langfuse.ps1, not by Terraform
  }
}

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_security_group" "langfuse" {
  count  = var.enable_langfuse ? 1 : 0
  name   = "${var.project}-langfuse"
  vpc_id = aws_vpc.main.id
  ingress {
    description     = "Langfuse, from CloudFront only"
    from_port       = 3000
    to_port         = 3000
    protocol        = "tcp"
    prefix_list_ids = [data.aws_ec2_managed_prefix_list.cloudfront.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_iam_role" "langfuse" {
  count = var.enable_langfuse ? 1 : 0
  name  = "${var.project}-langfuse"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ec2.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy_attachment" "langfuse_ssm" {
  count      = var.enable_langfuse ? 1 : 0
  role       = aws_iam_role.langfuse[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "langfuse" {
  count = var.enable_langfuse ? 1 : 0
  name  = "${var.project}-langfuse"
  role  = aws_iam_role.langfuse[0].name
}

# A fixed address, so CloudFront's origin stays the same across stops and starts.
resource "aws_eip" "langfuse" {
  count  = var.enable_langfuse ? 1 : 0
  domain = "vpc"
  tags   = { Name = "${var.project}-langfuse" }
}

resource "aws_cloudfront_distribution" "langfuse" {
  count   = var.enable_langfuse ? 1 : 0
  enabled = true
  comment = "${var.project} Langfuse"

  origin {
    origin_id   = "langfuse"
    domain_name = aws_eip.langfuse[0].public_dns
    custom_origin_config {
      http_port              = 3000
      https_port             = 443
      origin_protocol_policy = "http-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60
    }
  }

  default_cache_behavior {
    target_origin_id         = "langfuse"
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    cache_policy_id          = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_viewer.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

resource "aws_instance" "langfuse" {
  count                  = var.enable_langfuse ? 1 : 0
  ami                    = data.aws_ssm_parameter.al2023.value
  instance_type          = var.langfuse_instance_type
  subnet_id              = aws_subnet.public[0].id
  vpc_security_group_ids = [aws_security_group.langfuse[0].id]
  iam_instance_profile   = aws_iam_instance_profile.langfuse[0].name
  metadata_options {
    http_tokens = "required"
  }
  root_block_device {
    volume_size = 30
    volume_type = "gp3"
    encrypted   = true
  }
  user_data = templatefile("${path.module}/langfuse/user_data.sh.tftpl", {
    compose_file = filebase64("${path.module}/langfuse/docker-compose.yml")
    env_file = base64encode(join("\n", [
      "NEXTAUTH_URL=https://${aws_cloudfront_distribution.langfuse[0].domain_name}",
      "DB_PASSWORD=${random_password.langfuse["db"].result}",
      "LANGFUSE_SALT=${random_password.langfuse["salt"].result}",
      "LANGFUSE_ENCRYPTION_KEY=${random_id.langfuse["encryption"].hex}",
      "LANGFUSE_NEXTAUTH_SECRET=${random_password.langfuse["nextauth"].result}",
      "CLICKHOUSE_PASSWORD=${random_password.langfuse["clickhouse"].result}",
      "MINIO_PASSWORD=${random_password.langfuse["minio"].result}",
      "REDIS_PASSWORD=${random_password.langfuse["redis"].result}",
      "LANGFUSE_ADMIN_EMAIL=${var.langfuse_admin_email}",
      "LANGFUSE_ADMIN_PASSWORD=${random_password.langfuse["admin"].result}",
      "LANGFUSE_PUBLIC_KEY=${local.langfuse_public_key}",
      "LANGFUSE_SECRET_KEY=${local.langfuse_secret_key}",
    ]))
  })
  tags = { Name = "${var.project}-langfuse" }
  lifecycle {
    ignore_changes = [ami]
  }
}

resource "aws_eip_association" "langfuse" {
  count         = var.enable_langfuse ? 1 : 0
  instance_id   = aws_instance.langfuse[0].id
  allocation_id = aws_eip.langfuse[0].id
}
