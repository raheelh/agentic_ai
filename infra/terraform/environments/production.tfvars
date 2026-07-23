environment      = "production"
aws_region       = "us-west-2"
vpc_cidr         = "10.30.0.0/16"
cluster_version  = "1.30"

node_instance_types = ["m6i.xlarge"]
node_min_size       = 3
node_max_size       = 20
node_desired_size   = 6

db_instance_class       = "db.r6g.xlarge"
db_allocated_storage_gb = 200

redis_node_type          = "cache.r6g.xlarge"
redis_num_cache_clusters = 3

msk_instance_type      = "kafka.m5.xlarge"
msk_broker_count       = 3
msk_ebs_volume_size_gb = 500
