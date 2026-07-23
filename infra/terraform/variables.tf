variable "environment" {
  description = "Deployment environment name (staging|production)."
  type        = string

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be \"staging\" or \"production\"."
  }
}

variable "aws_region" {
  type    = string
  default = "us-west-2"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "cluster_version" {
  description = "EKS Kubernetes version."
  type        = string
  default     = "1.30"
}

variable "node_instance_types" {
  type    = list(string)
  default = ["m6i.large"]
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 10
}

variable "node_desired_size" {
  type    = number
  default = 3
}

variable "db_instance_class" {
  type    = string
  default = "db.r6g.large"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 100
}

variable "redis_node_type" {
  type    = string
  default = "cache.r6g.large"
}

variable "redis_num_cache_clusters" {
  description = "1 primary + N-1 replicas."
  type        = number
  default     = 2
}

variable "msk_instance_type" {
  type    = string
  default = "kafka.m5.large"
}

variable "msk_broker_count" {
  description = "Must be a multiple of the number of AZs used."
  type        = number
  default     = 3
}

variable "msk_ebs_volume_size_gb" {
  type    = number
  default = 200
}

variable "ecr_repository_names" {
  type = list(string)
  default = [
    "savora/orchestrator-agent",
    "savora/guest-experience-agent",
    "savora/kitchen-ops-agent",
    "savora/pricing-promo-agent",
    "savora/guest-care-agent",
    "savora/logistics-agent",
    "savora/api-gateway",
    "savora/db-migrate",
  ]
}

variable "anthropic_api_key" {
  description = "Populated from CI secrets (GH Actions), never committed. See .github/workflows/deploy-*.yml."
  type        = string
  sensitive   = true
  default     = ""
}

variable "slack_webhook_url" {
  type      = string
  sensitive = true
  default   = ""
}
