# Self-hosted Langfuse on a single EC2 machine with Docker Compose (the same stack as local development).
# Langfuse's official AWS module (EKS, Aurora, ElastiCache) is the production path; for a demo one machine
# is enough and costs a fraction. Open the UI from the networks in var.admin_cidrs; the backend sends
# traces over the private network. Shell access is through SSM Session Manager (no SSH keys, no port 22).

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

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_security_group" "langfuse" {
  count  = var.enable_langfuse ? 1 : 0
  name   = "${var.project}-langfuse"
  vpc_id = aws_vpc.main.id
  ingress {
    description     = "Traces from the backend"
    from_port       = 3000
    to_port         = 3000
    protocol        = "tcp"
    security_groups = [aws_security_group.backend.id]
  }
  dynamic "ingress" {
    for_each = length(var.admin_cidrs) > 0 ? [1] : []
    content {
      description = "Langfuse UI for admins"
      from_port   = 3000
      to_port     = 3000
      protocol    = "tcp"
      cidr_blocks = var.admin_cidrs
    }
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

resource "aws_eip" "langfuse" {
  count  = var.enable_langfuse ? 1 : 0
  domain = "vpc"
  tags   = { Name = "${var.project}-langfuse" }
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
    volume_size = 50
    volume_type = "gp3"
    encrypted   = true
  }
  user_data = templatefile("${path.module}/langfuse/user_data.sh.tftpl", {
    compose_file = filebase64("${path.module}/langfuse/docker-compose.yml")
    env_file = base64encode(join("\n", [
      "NEXTAUTH_URL=http://${aws_eip.langfuse[0].public_ip}:3000",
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
