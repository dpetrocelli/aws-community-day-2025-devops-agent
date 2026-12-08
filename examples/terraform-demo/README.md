# Terraform demo project

A deliberately bad Terraform project for the agent to analyze. **Do not apply it to a
real account.**

Planted problems:

- three `m5.2xlarge` instances for a small web tier, with unencrypted `gp2` root volumes
- a 500 GB unencrypted `gp2` data volume
- a security group that opens SSH (22) and MySQL (3306) to `0.0.0.0/0`
- an RDS instance that is public, unencrypted, single-AZ, without backups and with a hardcoded password
- an S3 bucket without a public access block or versioning

## Files

| File | Purpose |
|---|---|
| `main.tf` | The configuration |
| `.terraform.lock.hcl` | Provider version lock |
| `plan-detailed.json` | Output of `terraform show -json` for the plan. `analyze_terraform_project` reads it, so the cost and security analysis works without Terraform installed |

## Try it

From the repository root:

```bash
make example TYPE=terraform            # cost and security analysis of the plan
make example TYPE=terraform-validate   # terraform init + validate (needs the terraform CLI and network access)
```

Without an AWS account (local mode):

```bash
make local-demo LOCAL_QUERY="Analyze my Terraform project in examples/terraform-demo for cost optimization and security issues"
```

## Regenerate the plan

The plan was generated against the local emulator, so no AWS account was involved:

```bash
make local-up
cd examples/terraform-demo
export AWS_ENDPOINT_URL=http://localhost:4566 AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test AWS_REGION=us-east-1
terraform init
terraform plan -out=plan.out
terraform show -json plan.out | python3 -m json.tool > plan-detailed.json
```

The monthly cost in the analysis is an estimate from a static table of us-east-1
on-demand prices. Ask the agent for current prices to use the AWS Pricing API.
