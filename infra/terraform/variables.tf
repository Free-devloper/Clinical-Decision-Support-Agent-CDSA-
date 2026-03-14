variable "project_name" {
  type    = string
  default = "cdsa"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "alb_security_group_id" {
  type = string
}

variable "app_security_group_id" {
  type = string
}

variable "database_security_group_id" {
  type = string
}

variable "db_subnet_group_name" {
  type = string
}

variable "db_name" {
  type    = string
  default = "cdsa"
}

variable "db_username" {
  type      = string
  sensitive = true
}

variable "db_password" {
  type      = string
  sensitive = true
}

variable "db_instance_class" {
  type    = string
  default = "db.serverless"
}

variable "opensearch_instance_type" {
  type    = string
  default = "t3.small.search"
}

variable "ecs_execution_role_arn" {
  type = string
}

variable "ecs_task_role_arn" {
  type = string
}

variable "backend_image" {
  type = string
}
