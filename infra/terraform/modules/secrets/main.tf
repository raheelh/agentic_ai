# Secrets referenced by name (not value) from deploy/helm via the
# External Secrets Operator's SecretStore/ExternalSecret CRDs -- Terraform
# writes the values here, Kubernetes never sees them until a Pod actually
# needs them, and rotating a value means `terraform apply` + the operator's
# normal refresh interval, no redeploy required.

resource "aws_secretsmanager_secret" "database_url" {
  name = "savora/${var.environment}/database-url"
}

resource "aws_secretsmanager_secret_version" "database_url" {
  secret_id     = aws_secretsmanager_secret.database_url.id
  secret_string = var.database_url
}

resource "aws_secretsmanager_secret" "redis_url" {
  name = "savora/${var.environment}/redis-url"
}

resource "aws_secretsmanager_secret_version" "redis_url" {
  secret_id     = aws_secretsmanager_secret.redis_url.id
  secret_string = var.redis_url
}

resource "aws_secretsmanager_secret" "kafka_brokers" {
  name = "savora/${var.environment}/kafka-bootstrap-servers"
}

resource "aws_secretsmanager_secret_version" "kafka_brokers" {
  secret_id     = aws_secretsmanager_secret.kafka_brokers.id
  secret_string = var.kafka_brokers
}

resource "aws_secretsmanager_secret" "anthropic_api_key" {
  name = "savora/${var.environment}/anthropic-api-key"
}

resource "aws_secretsmanager_secret_version" "anthropic_api_key" {
  secret_id     = aws_secretsmanager_secret.anthropic_api_key.id
  secret_string = var.anthropic_api_key
}

resource "aws_secretsmanager_secret" "slack_webhook_url" {
  name = "savora/${var.environment}/slack-webhook-url"
}

resource "aws_secretsmanager_secret_version" "slack_webhook_url" {
  secret_id     = aws_secretsmanager_secret.slack_webhook_url.id
  secret_string = var.slack_webhook_url
}
