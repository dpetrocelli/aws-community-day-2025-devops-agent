# ⚡ QUICK SETUP - Modern AWS DevOps Agent Ready in 3 Minutes

## 🧰 Local Mode: no AWS account, $0

Run the whole agent on your machine: an AWS emulator in Docker stands in for the account
and a local Ollama model stands in for Bedrock. The `local-*` targets export fake
credentials and point every AWS call at `http://localhost:4566`, so nothing can reach
(or be billed by) a real AWS account.

**You need:** Docker, Python 3.10+ (tested on 3.12), and [Ollama](https://ollama.com) with a
tool-calling model.

```bash
# 1. Python environment (uv shown; plain venv + pip works too)
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt ollama

# 2. A local model that supports tool calling (default: qwen3:8b)
ollama pull qwen3:8b

# 3. Start the emulator, load the demo account, ask a question
make local-up
make local-seed
make local-demo
```

| Target | What it does |
|--------|--------------|
| `make local-up` | Starts the emulator (moto by default) and waits until it is healthy |
| `make local-seed` | Wipes the emulator and creates the demo account (safe to re-run) |
| `make local-demo` | One query, then exits. Override it with `LOCAL_QUERY="..."` |
| `make local-run` | Interactive chat against the emulator |
| `make local-status` | Shows the emulator container |
| `make local-down` | Stops and removes the emulator (state is in memory, so it is gone) |

Options, valid on every `local-*` target:

| Variable | Default | Use |
|----------|---------|-----|
| `OLLAMA_MODEL` | `qwen3:8b` | Any tool-calling model you already have, e.g. `OLLAMA_MODEL=qwen3.5:9b-q8_0` |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama on another host |
| `LOCAL_AWS_PORT` | `4566` | Change it if the port is taken. Pass the same value to every target |
| `EMULATOR` | `moto` | `floci` or `ministack` (only for `local-up`) |

### What the seed creates

A small account that is wasteful and insecure on purpose, so every kind of question has
something to find:

- 2 EC2 instances: `web-prod-1` (t3.micro, running) and `batch-forgotten` (m5.large, stopped)
- 2 unattached EBS volumes (100 GB gp2, 50 GB gp3) and 1 unassociated Elastic IP
- 1 security group with ports 22 and 3389 open to `0.0.0.0/0`
- 2 S3 buckets, one with a public-read bucket policy
- CloudWatch CPU datapoints (about 3%) and an alarm for the running instance
- Security Hub with 2 findings (1 CRITICAL, 1 HIGH), 1 AWS Config rule, an Organization
- A sample Cost Explorer bill: $782.65 across 6 services

### Queries that work against the seed

```bash
make local-demo LOCAL_QUERY="List the unused resources in us-east-1 with their monthly waste"
make local-demo LOCAL_QUERY="Inventory this account: EC2 instances with state and type, and the S3 buckets"
make local-demo LOCAL_QUERY="What did this account spend last month, broken down by service?"
make local-demo LOCAL_QUERY="Show the Security Hub findings with severity and affected resource"
make local-demo LOCAL_QUERY="Which security groups allow SSH or RDP from 0.0.0.0/0?"
make local-demo LOCAL_QUERY="Which AWS Config rules exist and what is their compliance status?"
```

The default `make local-demo` query should report 4 unused resources (2 volumes, 1 Elastic IP,
1 stopped instance) and $25.65 of monthly waste. Expect 1 to 3 minutes per answer with a
9B model on a laptop GPU; the agent sends 62 tool definitions on every call.

### Limits of local mode

- **Costs are sample data.** Emulators do not meter usage. The seed preloads one fixed bill
  into moto, and the agent gets that same bill whatever period or grouping it asks for.
  With Floci or MiniStack, Cost Explorer reads as $0.
- **AWS Config rules are listed but not evaluated.** The emulator stores the rule and never
  computes COMPLIANT or NON_COMPLIANT, so the agent reports the status as unknown.
- **Trusted Advisor lists its checks without results**, and Inspector has no findings.
- **No pricing, forecasts, rightsizing or Reserved Instance recommendations.** Those come from
  the AWS Pricing and Cost Explorer APIs, which no emulator implements. Asked for a price,
  a local model may answer from memory: do not trust those figures.
- **MCP servers are off** (`MCP_DISABLED=true`); the tools call the emulator through boto3.
- **Small models make mistakes.** They can pick the wrong tool or add details that are not in
  the tool output. Check resource IDs against `make local-seed` output when it matters.
- **Emulator coverage:** moto seeds all 10 steps. Floci 2.6.0 seeds 8 of 10 (rejects the public
  bucket policy, no Cost Explorer preload). MiniStack 1.5.47 seeds 7 of 10 (no Security Hub,
  no Organizations, no Cost Explorer preload).

### Still needs a real AWS account

Real billing data (Cost Explorer, forecasts, anomaly detection), live pricing, Compute
Optimizer and Reserved Instance recommendations, AWS Config evaluations, Trusted Advisor
results (Business or Enterprise support plan), Inspector scans, cross-account access through
assumed roles, Bedrock models, and the AgentCore deployment.

---

## ☁️ With an AWS account (Amazon Bedrock)

**You need:** Python 3.10+ (tested on 3.12), [uv](https://docs.astral.sh/uv/) (it runs the
AWS MCP servers), AWS credentials, and access to a Claude or Nova model in Amazon Bedrock.

### 1️⃣ Install

```bash
make setup                  # virtualenv, dependencies, MCP servers
source .venv/bin/activate
make mcp-check              # which MCP servers are installed
```

### 2️⃣ Configure

```bash
cp src/aws_devops_agent/config/.env.example src/aws_devops_agent/config/.env
# edit it: AWS_REGION, BEDROCK_MODEL_ID, optional GITHUB_PERSONAL_ACCESS_TOKEN
aws sts get-caller-identity # credentials work?
```

Any standard way of giving AWS credentials works (`aws configure`, `AWS_PROFILE`, SSO,
environment variables). All settings are listed in
[ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md).

GitHub is optional. Without a token the agent still analyzes repositories you have
locally and describes the pull requests it would open (dry run). With Docker installed
there is nothing to build for the GitHub MCP server; details in
[GITHUB_MCP_INTEGRATION.md](GITHUB_MCP_INTEGRATION.md).

### 3️⃣ Run

```bash
make run                                   # interactive chat
make query QUERY="Analyze my AWS costs for the last 30 days"
make dev                                   # scripted demo scenarios
```

A prompt that asks for a write action (pull request, push, deploy) is refused until you
confirm: type `yes` in the chat, or add `AGENT_CONFIRM=yes` to `make query`.

### 4️⃣ Try the examples

```bash
make example TYPE=cost                # costs of the account
make example TYPE=terraform           # cost and security analysis of examples/terraform-demo
make example TYPE=terraform-validate  # terraform init + validate (needs the terraform CLI)
make example TYPE=cdk                 # CDK report for examples/cdk-demo, written to reports/
make example TYPE=compliance          # SOC2 technical checks against the account
make example TYPE=security            # Security Hub, Config, Inspector, Trusted Advisor
make example TYPE=multi-account       # organization-wide cost report
make example TYPE=report              # cost report written to reports/
make example TYPE=pr                  # pull request rehearsal: dry run, nothing sent to GitHub
make example TYPE=github              # GitHub connectivity (needs a token)
```

The table in the main README maps each demo of the talk to its command:
["What the talk showed → how to reproduce it"](../README.md#-what-the-talk-showed--how-to-reproduce-it).

Optional CLIs: `terraform` for validation and planning, `cdk` (`npm install -g aws-cdk`)
to synthesize CDK apps. Without them the agent analyzes existing plans and templates.

## 🚀 Command reference

```bash
# Agent
make run                 # interactive mode
make query QUERY="..."   # one query (AGENT_CONFIRM=yes for write actions)
make dev                 # demo scenarios
make help                # every target

# Setup
make setup               # virtualenv + dependencies + MCP servers
make status              # what is installed
make clean               # remove the virtualenv and caches

# MCP servers
make mcp-install         # AWS MCP servers (+ GitHub server from source if Go is installed)
make mcp-check
make mcp-test

# Tests
make test                # offline suite: no AWS account, no network
make test-all            # also the live tests, with your AWS and GitHub configuration
make format              # black + isort

# Local mode (no AWS account): see the section at the top
make local-up && make local-seed
make local-demo          # one query with a local Ollama model
make local-run           # interactive
make local-down
```

Without `make`:

```bash
source .venv/bin/activate
PYTHONPATH=src python main.py --mode interactive
PYTHONPATH=src python main.py --query "Find unused resources" --no-account-selection --session-id new
PYTHONPATH=src python main.py --query "Create a pull request in my-org/infra with the fixes" --yes
```

## 🚀 AgentCore (production)

The agent runs on Amazon Bedrock AgentCore Runtime as a container
(`deployment/bedrock/`). The same image can be tested on your machine first.

```bash
# No AWS account, no cost: build the image and call it locally
make agentcore-build
make agentcore-test-local     # runs the image with Ollama + the emulator, calls /ping and /invocations
make agentcore-run-local      # same, and leaves it running
make agentcore-test           # call the local runtime again
make agentcore-logs           # logs of the local runtime
make agentcore-stop-local

# Real AWS account (costs money)
# optional: export AGENTCORE_ROLE_ARN=arn:aws:iam::<account-id>:role/<your-role>  (default: deploy.sh creates the role)
make agentcore-deploy         # asks for confirmation, pushes to ECR, creates or updates the runtime
make agentcore-status         # until the status is READY
make agentcore-invoke AGENTCORE_PROMPT="What can you do?"
make agentcore-destroy        # delete the runtime, its logs, the ECR repo and the role
```

Files: `app.py` (entrypoint), `Dockerfile`, `deploy.sh` (ECR + runtime, AWS CLI only),
`runtime-role-policy.json` and `iam-policy.json` (permissions for the execution role), `.env.example`.

Full walkthrough: [AGENTCORE_DEPLOYMENT_GUIDE.md](AGENTCORE_DEPLOYMENT_GUIDE.md).
Before a real deployment: [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md).

## 🔧 IAM permissions

The agent only reads from AWS. The complete policy for the AgentCore execution role is
[`deployment/bedrock/iam-policy.json`](../deployment/bedrock/iam-policy.json); remove the
services you do not use. For a first run from your laptop this is enough for the cost
demos:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "bedrock:InvokeModel",
                "bedrock:InvokeModelWithResponseStream",
                "ce:GetCostAndUsage",
                "ce:GetCostForecast",
                "ec2:DescribeInstances",
                "ec2:DescribeVolumes",
                "ec2:DescribeAddresses",
                "cloudwatch:GetMetricData",
                "pricing:GetProducts",
                "pricing:DescribeServices"
            ],
            "Resource": "*"
        }
    ]
}
```

Other accounts are reached only by assuming the roles in `CROSS_ACCOUNT_ROLES`
(or `CROSS_ACCOUNT_ROLE_NAME`); give those roles read-only access.

## 📖 Next steps

- [USER_MANUAL.md](USER_MANUAL.md) and [APP_USAGE.md](APP_USAGE.md): what to ask and which tools answer
- [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md): how write actions are gated
- [demos/](demos/): scripts that call the tools directly, without a model
