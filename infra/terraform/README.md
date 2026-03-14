# Terraform Notes

This stack provisions the core AWS footprint described in the CDSA implementation plan:

- ECS Fargate cluster and backend service
- Application Load Balancer
- Aurora PostgreSQL cluster
- OpenSearch domain for retrieval
- Cognito user pool and web client
- KMS, CloudWatch, S3, and Secrets Manager

Inputs such as subnet IDs, security groups, IAM role ARNs, and container image URIs are intentionally externalized so the stack can slot into an existing AWS landing zone.
