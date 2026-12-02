# A small VPC for the two things that need one: the Aurora database and the Langfuse machine.
# The backend Lambda is NOT in the VPC, so it reaches the internet (Gemini) and AWS APIs (Bedrock, SSM)
# directly, with no NAT gateway to pay for.

locals {
  zones = slice(data.aws_availability_zones.available.names, 0, 2)
}

resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.project }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.main.id
  availability_zone       = local.zones[count.index]
  cidr_block              = cidrsubnet(aws_vpc.main.cidr_block, 8, count.index)
  map_public_ip_on_launch = true
  tags                    = { Name = "${var.project}-public-${count.index}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# The database accepts connections from anywhere because Lambda has no fixed address. What protects it:
# TLS is required (rds.force_ssl), the password is 32 random characters, and it is never in git.
# Fully private needs the Lambda inside the VPC, which then needs a NAT gateway (~$32/month) for Gemini.
resource "aws_security_group" "database" {
  name   = "${var.project}-database"
  vpc_id = aws_vpc.main.id
  ingress {
    description = "PostgreSQL over TLS"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# Langfuse is reached only through its CloudFront distribution (HTTPS), never directly.
data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}
