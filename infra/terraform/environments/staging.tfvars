environment      = "staging"
aws_region       = "us-west-2"
vpc_cidr         = "10.20.0.0/16"
cluster_version  = "1.30"

node_instance_types = ["m6i.large"]
node_min_size       = 2
node_max_size       = 6
node_desired_size   = 2

db_instance_class       = "db.r6g.large"
db_allocated_storage_gb = 50

redis_node_type          = "cache.r6g.large"
redis_num_cache_clusters = 1

msk_instance_type      = "kafka.m5.large"
msk_broker_count       = 3
msk_ebs_volume_size_gb = 100
