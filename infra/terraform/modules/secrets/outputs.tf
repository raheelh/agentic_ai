output "secret_arns" {
  value = {
    database_url      = aws_secretsmanager_secret.database_url.arn
    redis_url         = aws_secretsmanager_secret.redis_url.arn
    kafka_brokers     = aws_secretsmanager_secret.kafka_brokers.arn
    anthropic_api_key = aws_secretsmanager_secret.anthropic_api_key.arn
    slack_webhook_url = aws_secretsmanager_secret.slack_webhook_url.arn
  }
}
