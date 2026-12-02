# The FastAPI backend on ECS Fargate, behind a load balancer that only CloudFront can reach.
# One task: the container re-seeds the demo data when it starts, so two tasks would race.

resource "aws_ecr_repository" "backend" {
  name                 = "${var.project}-backend"
  image_tag_mutability = "MUTABLE"
  force_delete         = true
}

resource "aws_secretsmanager_secret" "backend" {
  name                    = "${var.project}/backend"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "backend" {
  secret_id = aws_secretsmanager_secret.backend.id
  secret_string = jsonencode({
    DATABASE_URL        = local.database_url
    LLM_API_KEY         = var.llm_api_key
    LANGFUSE_SECRET_KEY = var.enable_langfuse ? local.langfuse_secret_key : ""
  })
}

resource "aws_cloudwatch_log_group" "backend" {
  name              = "/ecs/${var.project}-backend"
  retention_in_days = 14
}

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Used by ECS itself to pull the image, write logs and read the secret into the container.
resource "aws_iam_role" "task_execution" {
  name               = "${var.project}-task-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "task_execution" {
  role       = aws_iam_role.task_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "read_backend_secret" {
  role = aws_iam_role.task_execution.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "secretsmanager:GetSecretValue", Resource = aws_secretsmanager_secret.backend.arn }]
  })
}

resource "aws_ecs_cluster" "main" {
  name = var.project
}

locals {
  app_origin = "https://${aws_cloudfront_distribution.app.domain_name}"

  backend_environment = merge(
    {
      LLM_PROVIDER             = "gemini"
      LLM_MODEL                = var.llm_model
      FALLBACK_MODEL           = var.fallback_model
      JUDGE_MODEL              = var.judge_model
      LLM_REASONING_EFFORT     = "low"
      GROUNDING_CHECK          = "true"
      EMBEDDING_PROVIDER       = "gemini"
      EMBEDDING_MODEL          = "gemini-embedding-001"
      EMBEDDING_DIMENSIONS     = "768"
      RETRIEVAL_MIN_SIMILARITY = "0.64"
      DEMO_CLOCK               = "2026-12-01T09:00:00Z"
      FRONTEND_ORIGIN          = local.app_origin
      COOKIE_SECURE            = "true"
    },
    var.enable_langfuse ? {
      LANGFUSE_PUBLIC_KEY  = local.langfuse_public_key
      LANGFUSE_BASE_URL    = "http://${aws_instance.langfuse[0].private_ip}:3000"
      LANGFUSE_PUBLIC_URL  = "http://${aws_eip.langfuse[0].public_ip}:3000"
      LANGFUSE_PROJECT_ID  = "shopnest-support"
      LANGFUSE_ENVIRONMENT = "aws"
    } : {}
  )
  backend_secrets = concat(
    [for name in ["DATABASE_URL", "LLM_API_KEY"] : { name = name, valueFrom = "${aws_secretsmanager_secret.backend.arn}:${name}::" }],
    var.enable_langfuse ? [{ name = "LANGFUSE_SECRET_KEY", valueFrom = "${aws_secretsmanager_secret.backend.arn}:LANGFUSE_SECRET_KEY::" }] : []
  )
}

resource "aws_ecs_task_definition" "backend" {
  family                   = "${var.project}-backend"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.task_execution.arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name         = "backend"
    image        = "${aws_ecr_repository.backend.repository_url}:${var.backend_image_tag}"
    essential    = true
    portMappings = [{ containerPort = 8000, protocol = "tcp" }]
    environment  = [for name, value in local.backend_environment : { name = name, value = value }]
    secrets      = local.backend_secrets
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.backend.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "backend"
      }
    }
  }])
  # The secret must hold its values before a task can start.
  depends_on = [aws_secretsmanager_secret_version.backend]
}

resource "aws_lb" "backend" {
  name               = "${var.project}-api"
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id
  # A streamed answer can take a while; keep the connection open.
  idle_timeout = 120
}

resource "aws_lb_target_group" "backend" {
  name        = "${var.project}-api"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main.id
  health_check {
    path                = "/api/health"
    healthy_threshold   = 2
    unhealthy_threshold = 5
    interval            = 15
  }
  deregistration_delay = 10
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.backend.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend.arn
  }
}

resource "aws_ecs_service" "backend" {
  name            = "${var.project}-backend"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.backend.arn
  desired_count   = 1
  launch_type     = "FARGATE"
  # Stop the old task before starting the new one: only one may seed the database at a time.
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100
  health_check_grace_period_seconds  = 180
  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.backend.id]
    assign_public_ip = true
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.backend.arn
    container_name   = "backend"
    container_port   = 8000
  }
  depends_on = [aws_lb_listener.http]
}
