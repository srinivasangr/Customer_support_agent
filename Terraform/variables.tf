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

variable "llm_api_key" {
  description = "Gemini API key. Stored in Secrets Manager; never in the task definition."
  type        = string
  sensitive   = true
}

variable "llm_model" {
  type    = string
  default = "gemini-3.8-flash"
}

variable "fallback_model" {
  type    = string
  default = "gemini-3.7-flash"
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

variable "enable_langfuse" {
  description = "Run self-hosted Langfuse on one EC2 machine. Adds roughly $65 a month."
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

variable "admin_cidrs" {
  description = "Networks allowed to open the Langfuse UI, for example [\"203.0.113.7/32\"] (your IP)."
  type        = list(string)
  default     = []
}
