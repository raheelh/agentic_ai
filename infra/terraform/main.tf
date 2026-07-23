locals {
  name = "savora-${var.environment}"
  azs  = slice(data.aws_availability_zones.available.names, 0, 3)
}

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.8"

  name = local.name
  cidr = var.vpc_cidr

  azs             = local.azs
  private_subnets = [for i, az in local.azs : cidrsubnet(var.vpc_cidr, 4, i)]
  public_subnets  = [for i, az in local.azs : cidrsubnet(var.vpc_cidr, 4, i + 8)]
  database_subnets = [for i, az in local.azs : cidrsubnet(var.vpc_cidr, 4, i + 12)]

  enable_nat_gateway   = true
  single_nat_gateway   = var.environment != "production"
  enable_dns_hostnames = true

  public_subnet_tags = {
    "kubernetes.io/role/elb" = "1"
  }
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb"            = "1"
    "kubernetes.io/cluster/${local.name}"        = "shared"
  }
}

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 21.24"

  cluster_name    = local.name
  cluster_version = var.cluster_version

  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets

  cluster_endpoint_public_access = true

  eks_managed_node_groups = {
    default = {
      instance_types = var.node_instance_types
      min_size       = var.node_min_size
      max_size       = var.node_max_size
      desired_size   = var.node_desired_size

      labels = {
        "savora.dev/node-pool" = "default"
      }
    }
  }

  # cluster-autoscaler, aws-load-balancer-controller, external-dns,
  # external-secrets, and argo-rollouts are installed as Helm releases on
  # top of this cluster (see deploy/helm/README.md) rather than as
  # Terraform-managed addons, so app-level and platform-level release
  # cadences stay decoupled.

  tags = {
    Environment = var.environment
  }
}

module "ecr" {
  source = "./modules/ecr"

  repository_names = var.ecr_repository_names
  environment      = var.environment
}

module "rds" {
  source = "./modules/rds"

  environment                = var.environment
  name                       = local.name
  vpc_id                     = module.vpc.vpc_id
  subnet_ids                 = module.vpc.database_subnets
  allowed_security_group_ids = [module.eks.node_security_group_id]
  instance_class             = var.db_instance_class
  allocated_storage_gb       = var.db_allocated_storage_gb
  multi_az                   = var.environment == "production"
}

module "elasticache" {
  source = "./modules/elasticache"

  environment                = var.environment
  name                       = local.name
  vpc_id                     = module.vpc.vpc_id
  subnet_ids                 = module.vpc.private_subnets
  allowed_security_group_ids = [module.eks.node_security_group_id]
  node_type                  = var.redis_node_type
  num_cache_clusters         = var.redis_num_cache_clusters
}

module "msk" {
  source = "./modules/msk"

  environment                = var.environment
  name                       = local.name
  vpc_id                     = module.vpc.vpc_id
  subnet_ids                 = module.vpc.private_subnets
  allowed_security_group_ids = [module.eks.node_security_group_id]
  instance_type              = var.msk_instance_type
  broker_count               = var.msk_broker_count
  ebs_volume_size_gb          = var.msk_ebs_volume_size_gb
}

module "secrets" {
  source = "./modules/secrets"

  environment       = var.environment
  name              = local.name
  database_url = "postgresql+asyncpg://${module.rds.master_username}:${module.rds.master_password}@${module.rds.endpoint}/savora"
  # rediss:// (TLS) because the ElastiCache replication group is created with
  # transit_encryption_enabled = true -- redis-py/redis.asyncio dial TLS
  # automatically for this scheme, no extra client config needed.
  redis_url = "rediss://${module.elasticache.primary_endpoint}:6379/0"
  kafka_brokers     = module.msk.bootstrap_brokers_tls
  anthropic_api_key = var.anthropic_api_key
  slack_webhook_url = var.slack_webhook_url
}
