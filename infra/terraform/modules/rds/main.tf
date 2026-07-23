resource "random_password" "master" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "this" {
  name       = "${var.name}-db"
  subnet_ids = var.subnet_ids
}

resource "aws_security_group" "this" {
  name        = "${var.name}-rds"
  description = "Allow Postgres from the EKS node security group(s)"
  vpc_id      = var.vpc_id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group_rule" "ingress_from_eks" {
  for_each                 = toset(var.allowed_security_group_ids)
  type                     = "ingress"
  from_port                = 5432
  to_port                  = 5432
  protocol                 = "tcp"
  security_group_id        = aws_security_group.this.id
  source_security_group_id = each.value
}

# Postgres 16 on RDS supports the `vector` extension (pgvector) via the
# default parameter group's allowed extensions list -- no custom parameter
# group required as of the versions pinned here.
resource "aws_db_instance" "this" {
  identifier     = "${var.name}-postgres"
  engine         = "postgres"
  engine_version = "16.4"

  instance_class        = var.instance_class
  allocated_storage      = var.allocated_storage_gb
  max_allocated_storage  = var.allocated_storage_gb * 3
  storage_type           = "gp3"
  storage_encrypted      = true

  db_name  = "savora"
  username = "savora"
  password = random_password.master.result

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [aws_security_group.this.id]

  multi_az                     = var.multi_az
  backup_retention_period       = var.multi_az ? 14 : 3
  deletion_protection           = var.multi_az
  skip_final_snapshot           = !var.multi_az
  final_snapshot_identifier     = var.multi_az ? "${var.name}-postgres-final" : null
  performance_insights_enabled  = true
  auto_minor_version_upgrade    = true
  apply_immediately             = !var.multi_az

  tags = {
    Environment = var.environment
  }
}
