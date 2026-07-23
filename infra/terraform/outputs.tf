output "eks_cluster_name" {
  value = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "eks_oidc_provider_arn" {
  description = "For wiring IRSA roles (external-secrets, cluster-autoscaler, aws-load-balancer-controller)."
  value       = module.eks.oidc_provider_arn
}

output "ecr_repository_urls" {
  value = module.ecr.repository_urls
}

output "rds_endpoint" {
  value     = module.rds.endpoint
  sensitive = true
}

output "redis_primary_endpoint" {
  value = module.elasticache.primary_endpoint
}

output "msk_bootstrap_brokers_tls" {
  value = module.msk.bootstrap_brokers_tls
}

output "secrets_manager_arns" {
  value = module.secrets.secret_arns
}
