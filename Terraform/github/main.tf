# One-time setup so GitHub Actions can run the AWS operations (deploy, Langfuse on/off, reset, destroy):
#   - an S3 bucket that holds the main Terraform state, shared by your machine and GitHub
#   - GitHub's OpenID Connect sign-in, and a role only this repository's workflows can use (no AWS keys stored
#     in GitHub)
# Run once from this folder: terraform init; terraform apply. Its own small state stays on your machine.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.54"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "shopnest" }
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "github_repository" {
  description = "owner/name of the repository whose workflows may deploy."
  type        = string
  default     = "srinivasangr/Customer_support_agent"
}

variable "github_subject_prefix" {
  description = <<-EOT
    How GitHub names this repository in its sign-in token. Newer repositories use permanent IDs
    (owner@owner-id/name@repo-id), so a renamed or re-created repository can't take over the role. Read it with:
    gh api repos/OWNER/REPO/actions/oidc/customization/sub
  EOT
  type        = string
  default     = "repo:srinivasangr@27813137/Customer_support_agent@1480379721"
}

data "aws_caller_identity" "current" {}

# ---------- Terraform state ----------

resource "aws_s3_bucket" "state" {
  bucket = "shopnest-tfstate-${data.aws_caller_identity.current.account_id}"
  lifecycle {
    prevent_destroy = true # holds the record of everything deployed
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ---------- GitHub sign-in ----------

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

# Only jobs in this repository (identified by its permanent IDs) that run in the "aws" or "aws-destroy"
# GitHub environments can use the role.
# The name doesn't start with "shopnest-", so the deploy permissions (which manage shopnest-* roles) can't
# change this role.
resource "aws_iam_role" "github" {
  name = "github-actions-shopnest"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Condition = {
        StringEquals = { "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com" }
        StringLike = {
          "token.actions.githubusercontent.com:sub" = [
            "${var.github_subject_prefix}:environment:aws",
            "${var.github_subject_prefix}:environment:aws-destroy",
          ]
        }
      }
    }]
  })
}

# The same permissions as the deploy user's policy file.
resource "aws_iam_role_policy" "github" {
  name   = "deploy"
  role   = aws_iam_role.github.id
  policy = file("${path.module}/../deployer-policy.json")
}

output "state_bucket" {
  value = aws_s3_bucket.state.bucket
}

output "role_arn" {
  value = aws_iam_role.github.arn
}
