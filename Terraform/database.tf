# Aurora PostgreSQL Serverless v2 with pgvector: store data, chats, traces, policy embeddings and the agent's
# memory. It scales to 0 when idle (only storage is billed) and resumes on the next request in about 15 seconds.

resource "random_password" "database" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "main" {
  name       = var.project
  subnet_ids = aws_subnet.public[*].id
}

resource "aws_rds_cluster_parameter_group" "main" {
  name   = "${var.project}-aurora-pg17"
  family = "aurora-postgresql17"
  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot" # a static setting; it was in place before the database first started
  }
}

resource "aws_rds_cluster" "main" {
  cluster_identifier              = var.project
  engine                          = "aurora-postgresql"
  engine_mode                     = "provisioned"
  engine_version                  = "17.11"
  database_name                   = "shopnest"
  master_username                 = "shopnest"
  master_password                 = random_password.database.result
  db_subnet_group_name            = aws_db_subnet_group.main.name
  vpc_security_group_ids          = [aws_security_group.database.id]
  db_cluster_parameter_group_name = aws_rds_cluster_parameter_group.main.name
  storage_encrypted               = true
  # Demo settings: the backend loads the demo data into an empty database, so there is nothing to keep.
  backup_retention_period = 1
  skip_final_snapshot     = true
  deletion_protection     = false
  apply_immediately       = true

  serverlessv2_scaling_configuration {
    min_capacity             = 0
    max_capacity             = var.db_max_capacity
    seconds_until_auto_pause = 600
  }
}

resource "aws_rds_cluster_instance" "main" {
  identifier           = "${var.project}-1"
  cluster_identifier   = aws_rds_cluster.main.id
  instance_class       = "db.serverless"
  engine               = aws_rds_cluster.main.engine
  engine_version       = aws_rds_cluster.main.engine_version
  db_subnet_group_name = aws_db_subnet_group.main.name
  publicly_accessible  = true
  apply_immediately    = true
}

locals {
  database_url = "postgresql+psycopg://shopnest:${random_password.database.result}@${aws_rds_cluster.main.endpoint}:5432/shopnest?sslmode=require"
}
