variable "region" {
  type    = string
  default = "ap-southeast-1"
}

variable "name" {
  type    = string
  default = "uptime-monitor"
}

variable "image" {
  type        = string
  description = "Container image the server can pull without logging in (a public GHCR package)."
}

variable "instance_type" {
  type    = string
  default = "t3.micro"
}
