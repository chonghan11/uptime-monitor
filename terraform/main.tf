terraform {
  required_version = ">= 1.10"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
  # State is local by default. To keep it in S3, create a bucket and uncomment:
  # backend "s3" {
  #   bucket       = "your-state-bucket"
  #   key          = "uptime-monitor/terraform.tfstate"
  #   region       = "ap-southeast-1"
  #   use_lockfile = true
  #   encrypt      = true
  # }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = var.name }
  }
}
