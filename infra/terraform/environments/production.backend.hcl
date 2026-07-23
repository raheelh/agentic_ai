bucket         = "savora-terraform-state-production"
key            = "savora/production/terraform.tfstate"
region         = "us-west-2"
dynamodb_table = "savora-terraform-locks-production"
encrypt        = true
