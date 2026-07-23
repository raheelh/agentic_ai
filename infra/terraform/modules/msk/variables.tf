variable "environment" {
  type = string
}

variable "name" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "allowed_security_group_ids" {
  type = list(string)
}

variable "instance_type" {
  type = string
}

variable "broker_count" {
  type = number
}

variable "ebs_volume_size_gb" {
  type = number
}
