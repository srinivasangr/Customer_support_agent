# PostgreSQL 17 with pgvector (the seed runs CREATE EXTENSION vector). Holds the store data, chats,
# traces, policy embeddings and the agent's memory (LangGraph checkpoints).

resource "random_password" "database" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "main" {
  name       = var.project
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "main" {
  identifier             = var.project
  engine                 = "postgres"
  engine_version         = "17"
  instance_class         = "db.t4g.micro"
  allocated_storage      = 20
  storage_type           = "gp3"
  storage_encrypted      = true
  db_name                = "shopnest"
  username               = "shopnest"
  password               = random_password.database.result
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.database.id]
  publicly_accessible    = false
  # Demo settings: the data is re-seeded on every deploy, so there is nothing to keep.
  backup_retention_period = 1
  skip_final_snapshot     = true
  deletion_protection     = false
  apply_immediately       = true
}

locals {
  database_url = "postgresql+psycopg://shopnest:${random_password.database.result}@${aws_db_instance.main.address}:5432/shopnest"
}
