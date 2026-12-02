# The FastAPI backend as a Lambda function (container image), reached only through CloudFront.
# It costs nothing while no one is chatting. The Lambda Web Adapter in the image streams answers back.

resource "aws_ecr_repository" "backend" {
  name                 = "${var.project}-backend"
  image_tag_mutability = "MUTABLE"
  force_delete         = true
}

resource "aws_ecr_lifecycle_policy" "backend" {
  repository = aws_ecr_repository.backend.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 5 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}

# CloudFront sends this with every request; the backend refuses requests without it.
resource "random_password" "origin_secret" {
  length  = 40
  special = false
}

resource "aws_iam_role" "backend" {
  name = "${var.project}-backend"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy_attachment" "backend_logs" {
  role       = aws_iam_role.backend.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "backend" {
  role = aws_iam_role.backend.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [{
        Sid      = "BedrockModels"
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = "*"
      }],
      var.enable_langfuse ? [{
        Sid      = "LangfuseSwitch"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = aws_ssm_parameter.langfuse_switch[0].arn
      }] : []
    )
  })
}

resource "aws_cloudwatch_log_group" "backend" {
  name              = "/aws/lambda/${var.project}-backend"
  retention_in_days = 14
}

locals {
  backend_environment = merge(
    {
      DATABASE_URL             = local.database_url
      SEED_IF_EMPTY            = "true"
      ORIGIN_SECRET            = random_password.origin_secret.result
      COOKIE_SECURE            = "true"
      LLM_PROVIDER             = var.llm_provider
      LLM_MODEL                = var.llm_model
      FALLBACK_MODEL           = var.fallback_model
      FALLBACK_PROVIDER        = var.fallback_provider
      JUDGE_MODEL              = var.judge_model
      LLM_API_KEY              = var.llm_api_key
      LLM_REASONING_EFFORT     = var.llm_provider == "gemini" ? "low" : ""
      GROUNDING_CHECK          = "true"
      EMBEDDING_PROVIDER       = "gemini"
      EMBEDDING_MODEL          = "gemini-embedding-001"
      EMBEDDING_DIMENSIONS     = "768"
      RETRIEVAL_MIN_SIMILARITY = "0.64"
      DEMO_CLOCK               = "2026-12-01T09:00:00Z"
      FLUSH_TRACES_EACH_TURN   = "true"
    },
    var.enable_langfuse ? {
      LANGFUSE_PUBLIC_KEY       = local.langfuse_public_key
      LANGFUSE_SECRET_KEY       = local.langfuse_secret_key
      LANGFUSE_BASE_URL         = "https://${aws_cloudfront_distribution.langfuse[0].domain_name}"
      LANGFUSE_PROJECT_ID       = "shopnest-support"
      LANGFUSE_ENVIRONMENT      = "aws"
      LANGFUSE_SWITCH_PARAMETER = aws_ssm_parameter.langfuse_switch[0].name
    } : {}
  )
}

resource "aws_lambda_function" "backend" {
  function_name                  = "${var.project}-backend"
  role                           = aws_iam_role.backend.arn
  package_type                   = "Image"
  image_uri                      = "${aws_ecr_repository.backend.repository_url}:${var.backend_image_tag}"
  architectures                  = ["x86_64"]
  memory_size                    = var.lambda_memory_mb
  timeout                        = 120
  reserved_concurrent_executions = var.lambda_max_concurrency
  environment {
    variables = local.backend_environment
  }
  depends_on = [aws_cloudwatch_log_group.backend, aws_iam_role_policy_attachment.backend_logs]
}

# Public URL with streaming. Only CloudFront knows the origin secret, so calls around the CDN are refused.
resource "aws_lambda_function_url" "backend" {
  function_name      = aws_lambda_function.backend.function_name
  authorization_type = "NONE"
  invoke_mode        = "RESPONSE_STREAM"
}
