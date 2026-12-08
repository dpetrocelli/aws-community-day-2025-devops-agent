# Example projects

Small infrastructure projects for trying the agent. Both are **wasteful and insecure on
purpose**, so there is something to find. Do not deploy them to a real account.

| Folder | What it is | Used by |
|---|---|---|
| [`terraform-demo/`](terraform-demo/) | Terraform project (VPC, 3 oversized EC2 instances, a public unencrypted RDS database, an S3 bucket) with a pre-generated plan | `make example TYPE=terraform`, `TYPE=terraform-validate`, `TYPE=pr` |
| [`cdk-demo/`](cdk-demo/) | CDK app in Python with the same kind of problems and a pre-synthesized template | `make example TYPE=cdk` |

Point the agent at your own project by naming its path in the prompt, or with
`TERRAFORM_DEMO=path` / `CDK_DEMO=path` on the `make example` command line.
