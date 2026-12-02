variable "region" {
  description = "AWS region for everything except CloudFront (which is global)."
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Name prefix for every resource."
  type        = string
  default     = "shopnest"
}

variable "llm_provider" {
  description = "gemini (needs llm_api_key) or bedrock (uses the Lambda's AWS role, no key)."
  type        = string
  default     = "gemini"
}

variable "llm_api_key" {
  description = "Gemini API key. Set it with the TF_VAR_llm_api_key environment variable rather than in a file."
  type        = string
  sensitive   = true
  default     = ""
}

variable "llm_model" {
  type    = string
  default = "gemini-3.8-flash"
}

variable "fallback_model" {
  description = "Backup model, used when the main one fails. On another provider, so one outage doesn't take out both."
  type        = string
  default     = "openai.gpt-oss-120b-1:0"
}

variable "fallback_provider" {
  description = "Provider of the backup model: bedrock (no key; the Lambda's role) or gemini."
  type        = string
  default     = "bedrock"
}

variable "judge_model" {
  type    = string
  default = "gemini-3.5-flash-lite"
}

variable "backend_image_tag" {
  description = "Tag of the backend image in ECR. deploy.ps1 pushes 'latest'."
  type        = string
  default     = "latest"
}

variable "lambda_memory_mb" {
  description = "Memory (and with it CPU) for the backend Lambda."
  type        = number
  default     = 1024
}

variable "lambda_max_concurrency" {
  description = "Most backend instances at once: caps cost and abuse. Each streamed answer holds one."
  type        = number
  default     = 10
}

variable "db_max_capacity" {
  description = "Aurora Serverless v2 upper limit in ACUs (1 ACU is about 2 GB of memory). It scales down to 0 when idle."
  type        = number
  default     = 2
}

variable "enable_langfuse" {
  description = "Create the self-hosted Langfuse machine. It runs only when switched on (langfuse.ps1 on)."
  type        = bool
  default     = true
}

variable "langfuse_instance_type" {
  description = "Langfuse recommends 4 vCPU and 16 GB for production. 2 vCPU and 8 GB is enough for a demo."
  type        = string
  default     = "t3.large"
}

variable "langfuse_admin_email" {
  description = "Login for the Langfuse web UI. The password is generated; see the outputs."
  type        = string
  default     = "admin@shopnest.local"
}
