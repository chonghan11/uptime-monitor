resource "random_password" "db" {
  length  = 32
  special = false # keeps it safe inside a connection URL
}

# Note: the password is also stored in Terraform state, so never commit state files.
resource "aws_ssm_parameter" "db_password" {
  name  = "/${var.name}/db-password"
  type  = "SecureString"
  value = random_password.db.result
}

resource "aws_db_subnet_group" "main" {
  name       = var.name
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "main" {
  identifier              = var.name
  engine                  = "postgres"
  engine_version          = "17"
  instance_class          = "db.t4g.micro"
  allocated_storage       = 20
  storage_type            = "gp3"
  storage_encrypted       = true
  db_name                 = "uptime"
  username                = "uptime"
  password                = random_password.db.result
  db_subnet_group_name    = aws_db_subnet_group.main.name
  vpc_security_group_ids  = [aws_security_group.db.id]
  publicly_accessible     = false
  backup_retention_period = 1

  # Chosen so `terraform destroy` removes everything after a practice session. Not for real data.
  skip_final_snapshot = true
  deletion_protection = false
}
