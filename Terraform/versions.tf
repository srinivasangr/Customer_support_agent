terraform {
  required_version = ">= 1.10"
  # State is shared by your machine and GitHub Actions. The bucket name comes from backend.hcl (local, written by
  # the one-time setup in github/) or from the TF_STATE_BUCKET variable on GitHub.
  backend "s3" {
    key          = "shopnest/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.54"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = var.project }
  }
}

data "aws_availability_zones" "available" {
  state = "available"
}
