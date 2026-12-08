# AWS DevOps Agent — Strands + Bedrock AgentCore + MCP

> **Demo project from the talk _"Agente de optimización de operaciones en la nube con Strands, Bedrock y MCP"_**
> (Cloud operations optimization agent with Strands, Bedrock and MCP), presented at
> **AWS Community Day Argentina 2025** (Córdoba, September 13, 2025) by
> **[David Petrocelli](https://github.com/dpetrocelli)** and **[Facundo Creus](https://github.com/fakush)**.
>
> One agent, many tools: cost analysis, IaC validation, compliance checks and pull requests on GitHub.
> It is a learning and demo project, shared as-is under the MIT License. Write-up of the event:
> [My First AWS Community Day Experience](https://dpetrocelli.dev/2025/09/21/my-first-aws-community-day-experience/).

🚀 **Production-ready AWS DevOps automation agent** built with modern Python best practices, using Strands framework + Bedrock Agent Core deployment, integrating official AWS MCP servers for real-time optimization, compliance, and infrastructure management.

## 📚 Essential Documentation

### **🚀 Get Started**
- ⚡ **[Quick Setup](docs/QUICK_SETUP.md)** - Get the agent running in 3 minutes with step-by-step installation
- 📖 **[User Manual](docs/USER_MANUAL.md)** - Complete guide to using the AWS DevOps Agent with detailed examples and workflows
- 🚀 **[App Info](docs/APP_INFO.md)** - Comprehensive overview of features, architecture, and implementation status

## 🎯 What This Does

This agent transforms AWS DevOps operations into intelligent, automated processes:

- **Real-time cost optimization** with AWS Pricing API integration
- **Infrastructure as Code analysis** for Terraform, CloudFormation and CDK
- **Security and compliance validation** (SOC2, HIPAA, PCI-DSS, ISO27001)
- **Multi-account AWS operations** across organizations
- **GitHub MCP integration** with repository management and PR automation
- **Document generation** with automatic report creation in organized folders

## 🎤 What the talk showed → how to reproduce it

Every demo from the talk, the command that reproduces it, and whether it runs in
**local mode**: an AWS emulator in Docker plus a local model through Ollama, so no AWS
account, no Bedrock access and no GitHub token are needed. Local mode was checked with
the moto emulator and `qwen3.5:9b` (December 2026).

Set up once:

```bash
make setup                         # virtualenv + dependencies
make local-up && make local-seed   # emulator with a small, wasteful, insecure "account"
ollama pull qwen3:8b               # or pass OLLAMA_MODEL=<a tool-calling model you have>
```

Then run any row. The *AWS account* column is the same prompt against your real account
and Bedrock; the *Local mode* column runs it against the emulator.

| # | What the talk showed | AWS account + Bedrock | Local mode (emulator + Ollama) | Local status |
|---|---|---|---|---|
| 1 | **Chat about the account**: "Analyze my AWS costs for the last 30 days" → total spend, top services, savings | `make run`, then type the prompt. One shot: `make example TYPE=cost` | `make local-demo LOCAL_QUERY="Analyze my AWS costs for the last 30 days"` | ⚠️ Partial. The agent runs and reports the unused resources seeded in the emulator, but emulators have no billing data, so Cost Explorer answers $0 and the agent says so. Spend and top services need a real account |
| 2 | **Terraform repo + pull request**: analyze a Terraform repository and open a PR with cost recommendations | `make run`, then: `Analyze my Terraform repository in examples/terraform-demo for best practices - Create a pull request in <owner>/<repo> with cost optimization recommendations` and answer `yes` | `make local-demo AGENT_CONFIRM=yes LOCAL_QUERY="Analyze my Terraform repository in examples/terraform-demo for best practices - Create a pull request in your-org/your-repo with cost optimization recommendations"` | ✅ Works as a dry run. The agent analyzes the plan and prices, then describes the branch, file and pull request it would create; nothing is sent to GitHub. Slow on a small model (3 to 6 minutes). A real PR needs `GITHUB_PERSONAL_ACCESS_TOKEN` |
| 3 | **Terraform validation**: "Validate my Terraform configuration" | `make example TYPE=terraform-validate` | `make local-demo LOCAL_QUERY="Validate my Terraform configuration in examples/terraform-demo"` | ✅ Works. Needs the `terraform` CLI and network access for `terraform init`. The plan analysis (`make example TYPE=terraform`) needs neither: it reads the versioned plan and finds 14 planted issues |
| 4 | **CDK report**: "Generate a CDK optimization report for my project" → file in `reports/` | `make example TYPE=cdk` | `make local-demo LOCAL_QUERY="Generate a CDK optimization report for my project in examples/cdk-demo"` | ✅ Works. Writes `reports/cdk-analysis/*.md`. Without the CDK CLI it analyzes the versioned `cdk.out` template instead of running `cdk synth` |
| 5 | **Security pull request**: "Create a pull request with security improvements" | `make query AGENT_CONFIRM=yes QUERY="Create a pull request in <owner>/<repo> with security improvements for the Terraform project in examples/terraform-demo"` | `make local-demo AGENT_CONFIRM=yes LOCAL_QUERY="Create a pull request in your-org/your-repo with security improvements for the Terraform project in examples/terraform-demo"` | ✅ Works as a dry run, same as row 2: it finds the 14 planted issues and prepares the PR with the fixes |
| 6 | **Repository tour**: project layout and `make help` | `make help` | `make help` | ✅ Works |
| 7 | **AgentCore**: `make agentcore-test-local`, `agentcore-configure`, `agentcore-deploy` (not run on stage), `agentcore-status` | See [AgentCore Deployment Guide](docs/AGENTCORE_DEPLOYMENT_GUIDE.md) | See the guide: `make agentcore-test-local` is the path without AWS | See the guide |

Features named on the slides, beyond the live demos:

| Feature | AWS account + Bedrock | Local mode | Local status |
|---|---|---|---|
| Compliance against SOC2, HIPAA, PCI-DSS, ISO27001 | `make example TYPE=compliance` | `make local-demo LOCAL_QUERY="Check my AWS infrastructure for SOC2 compliance"` | ✅ Works. Live checks against the emulator: 6 of 6 SOC2 controls fail on the seeded account (SSH/RDP open, unencrypted volumes, public bucket, no TLS-only bucket policy, no CloudTrail, no root MFA) |
| Security posture (Security Hub, Config, Inspector, Trusted Advisor) | `make example TYPE=security` | `make local-demo LOCAL_QUERY="Review the security findings in this account"` | ⚠️ Partial. Security Hub findings come from the emulator. moto does not implement the Config compliance and Trusted Advisor calls; the agent reports those as unavailable |
| Multi-account view of the organization | `make example TYPE=multi-account` | `make local-demo LOCAL_QUERY="Generate a multi-account cost report for my organization"` | ⚠️ Partial. The organization and its accounts come from the emulator, but the seed has one account and costs are $0 (no billing data in emulators) |
| Report generation ("...and write me a report for management") | `make example TYPE=report` | `make local-demo LOCAL_QUERY="Generate a cost analysis report for my AWS infrastructure"` | ✅ Works. Writes `reports/cost-analysis/*.md`. The cost figures are $0 for the same reason as demo 1; the unused resources are real |
| MCP servers (AWS billing, pricing, CloudWatch, GitHub) | `make mcp-install`, `make mcp-check`, `make mcp-test` | Off by default (`MCP_DISABLED=true`): the tools call the emulator with boto3. `LOCAL_MCP=1` turns them on | ➖ Not exercised locally: the AWS MCP servers need real AWS endpoints |

Notes:

- **Pull requests are never opened by accident.** A prompt that asks for one is refused
  until you confirm (`yes` in interactive mode, `AGENT_CONFIRM=yes` for one query).
  Without `GITHUB_PERSONAL_ACCESS_TOKEN`, or with `GITHUB_DRY_RUN=true`, the agent only
  describes the branch, file and pull request it would create. `make example TYPE=pr`
  is that rehearsal. For a real one, use a repository you can throw away first.
  Details: [GitHub MCP Integration](docs/GITHUB_MCP_INTEGRATION.md).
- **Demo projects** live in [`examples/`](examples/): a Terraform project and a CDK app,
  both insecure and oversized on purpose. Name your own path in the prompt to analyze
  your project.
- **Small local models are less reliable than Claude on Bedrock.** They sometimes stop
  after announcing a step instead of calling the tool; run the query again or use a
  larger model (`OLLAMA_MODEL=...`). Reasoning models also spend output tokens on
  thinking: if a long request ends with "maximum token limit", raise
  `OLLAMA_MAX_TOKENS` (default 8192).
- The scripted demos in [`docs/demos/`](docs/demos/) call the tools directly, without a
  model: `PYTHONPATH=src .venv/bin/python docs/demos/demo_terraform_analysis.py`.

## 🏗️ Architecture

```
Strands Framework          →         Bedrock Agent Core
┌─────────────────────────┐          ┌─────────────────────────┐
│ AWS DevOps Agent        │    →     │ AWS Bedrock Runtime     │
│ ├── Cost Optimization   │          │ ├── Claude (Bedrock)    │
│ ├── IaC Analysis        │          │ ├── HTTP API Service    │
│ ├── Compliance Check    │          │ └── /invocations        │
│ ├── Multi-Account Mgmt  │          └─────────────────────────┘
│ └── GitHub Automation   │          
└─────────────────────────┘          
              │
    ┌─────────▼──────────┐
    │    AWS MCP Servers │
    │ ├── Pricing        │
    │ ├── DynamoDB       │
    │ ├── Cost Explorer  │
    │ ├── CloudWatch     │
    │ └── GitHub         │
    └────────────────────┘
```

## 📁 Project Structure

```
aws-community-day-2025-devops-agent/
├── main.py                          # 🚀 Main entry point
├── pyproject.toml                   # 📦 Modern Python configuration  
├── requirements.txt                 # 📋 Production dependencies
├── requirements_dev.txt             # 🔧 Development dependencies
├── examples/                        # 🧪 Demo Terraform project and CDK app
│
├── src/aws_devops_agent/           # 📂 Main package (modern src/ layout)
│   ├── __init__.py
│   ├── main.py                     # Core agent implementation
│   ├── config/                     # ⚙️ Configuration management
│   │   ├── .env.example            # 🔐 Environment template
│   │   ├── env_config.py           # Model, region and MCP settings
│   │   └── safety_config.py
│   ├── tools/                      # 🛠️ Organized AWS DevOps tools
│   │   ├── __init__.py
│   │   ├── aws_cost/              # 💰 Cost optimization
│   │   │   ├── __init__.py
│   │   │   ├── pricing.py         # AWS pricing analysis
│   │   │   ├── optimization.py    # Cost Explorer integration
│   │   │   ├── resources.py       # Live resource scanning
│   │   │   └── multi_account.py   # Multi-account operations
│   │   ├── aws_iac/               # 🏗️ Infrastructure as Code
│   │   │   ├── __init__.py
│   │   │   └── terraform.py       # Terraform/CloudFormation
│   │   ├── aws_compliance/        # 🔒 Security & compliance
│   │   │   ├── __init__.py
│   │   │   └── security.py        # SOC2, HIPAA, PCI-DSS, ISO27001
│   │   └── github/                # 📱 GitHub integration
│   │       ├── __init__.py
│   │       └── integration.py     # PR automation
│   └── mcp_clients/               # 🔌 MCP client integration
│       ├── __init__.py
│       ├── mcp_client.py          # Unified MCP client
│       ├── aws_mcp_client.py      # AWS-specific client
│       ├── strands_mcp_client.py  # Strands-native client
│       └── github_mcp_client.py   # GitHub MCP client
│
├── deployment/bedrock/             # 🚀 Production deployment
│   └── app.py                      # Bedrock Agent Core app
├── scripts/                       # 🔧 Setup and utility scripts
│   └── setup.sh
├── tests/                         # 🧪 Organized testing
│   ├── unit/                      # Unit tests
│   ├── integration/               # Integration tests
│   └── cdk/, terraform/, security/, document_generation/
└── docs/                          # 📚 Documentation
    ├── APP_INFO.md
    └── APP_USAGE.md               # 📖 Comprehensive usage guide
```

## 🚀 Quick Start

> **📖 For detailed setup instructions, see [Quick Setup Guide](docs/QUICK_SETUP.md)**

### Prerequisites
- Python 3.10+
- uv package manager (runs the AWS MCP servers)
- AWS credentials with Amazon Bedrock model access, **or** Docker + Ollama for local mode (no AWS account)

### **🚀 EASY WAY (Recommended)**
```bash
# Complete setup and run in one command
make setup
source .venv/bin/activate
make run
```

### **🔧 Manual Installation**
```bash
# 1. Clone repository
git clone https://github.com/dpetrocelli/aws-community-day-2025-devops-agent
cd aws-community-day-2025-devops-agent

# 2. Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Install MCP Servers
make mcp-install

# 5. Configure environment
cp src/aws_devops_agent/config/.env.example src/aws_devops_agent/config/.env
# Edit it: region, model, optional GitHub token

# 6. Run the agent
PYTHONPATH=src python main.py --mode interactive
```

### **Available Commands**
```bash
# Main Commands
make run               # Start interactive mode - MAIN COMMAND
make dev               # Start demo mode
make query QUERY="your query"  # Single query

# Setup & Installation
make setup             # Complete setup: create venv, install deps, install MCP servers
make install           # Alias for setup (same as make setup)
make clean             # Clean up temporary files and virtual environment

# MCP Server Management
make mcp-check         # Check if MCP servers are installed
make mcp-install       # Install AWS MCP servers + GitHub MCP server
make mcp-test          # Test MCP server connections

# Development & Testing
make test              # Run all offline tests (no AWS account, no network)
make test-integration  # Run integration tests (requires GitHub config)
make format            # Format code

# Examples & Demos
make example TYPE=cost # Run cost analysis example
make example TYPE=terraform  # Analyze examples/terraform-demo
make example TYPE=cdk  # CDK report for examples/cdk-demo
make example TYPE=pr   # Pull request rehearsal (dry run, nothing sent to GitHub)

# Local mode (no AWS account)
make local-up && make local-seed   # Start and seed the AWS emulator
make local-demo        # One query with a local Ollama model
make local-run         # Interactive agent against the emulator
make local-down        # Stop the emulator
```

## 💬 Example Conversations

### Cost Analysis
```
👤 analyze
🤖 I'll analyze your AWS infrastructure costs using the Cost Explorer MCP Server...

📊 Cost Analysis Summary (Last 30 Days):
• Total Spend: $1,234.56
• Top Service: EC2 (37% - $456.78)
• Growth: +12.5% vs previous month

🎯 Top Recommendations:
1. Reserved Instances: Save up to $164/month on EC2
2. S3 Intelligent Tiering: Save 68% on infrequent access
3. Rightsize underutilized t3.large instances

💡 Quick Wins:
• Enable Cost Anomaly Detection
• Set up billing alerts at $1,500
• Review 8 idle EBS volumes ($23/month savings)
```

### Instance Comparison
```
👤 compare t3.medium,m5.large for web application
🤖 I'll compare these instances for web application workloads...

💰 Cost Comparison (us-east-1, 24/7 usage):

t3.medium:
• On-Demand: $30.37/month
• Reserved (1yr): $19.54/month (36% savings)
• Best for: Variable web traffic, burst capability

m5.large:
• On-Demand: $70.08/month  
• Reserved (1yr): $44.90/month (36% savings)
• Best for: Consistent high traffic, memory-intensive apps

🎯 Recommendation: 
Start with t3.medium for cost efficiency. Upgrade to m5.large when:
• CPU utilization consistently >70%
• Memory usage >6GB consistently
• Response time SLA requirements increase
```

## 🛠️ Advanced Usage

### From Python
```python
import asyncio
from aws_devops_agent.main import AWSDevOpsAgentV2

agent = AWSDevOpsAgentV2(session_id="new", interactive_account_selection=False)
print(asyncio.run(agent.chat(
    "Compare EC2 costs between us-east-1, eu-west-1 and ap-southeast-1 "
    "for an m5.large instance running 24/7."
)))

# Write actions (pull requests, pushes, deploys) are refused unless confirmed:
asyncio.run(agent.chat("Create a pull request in my-org/infra with the fixes", confirmed=True))
```

### As a CLI
```bash
pip install -e .
aws-devops-agent --mode interactive
aws-devops-agent --query "Find unused resources in us-east-1" --no-account-selection --session-id new
```

## 🚀 Deployment

Development commands:

```bash
make test       # offline tests
make format     # black + isort
```

Production deployment on Amazon Bedrock AgentCore is covered step by step in the
[AgentCore Deployment Guide](docs/AGENTCORE_DEPLOYMENT_GUIDE.md).

## 🔧 Configuration

### Environment Variables
```bash
export AWS_DEFAULT_REGION=us-east-1
export AWS_PROFILE=default
export BEDROCK_REGION=us-east-1
```

### Required AWS Permissions
```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "ce:GetCostAndUsage",
                "ce:GetForecast",
                "cloudwatch:GetMetricData",
                "cloudwatch:DescribeAlarms",
                "logs:StartQuery",
                "logs:GetQueryResults",
                "pricing:GetProducts",
                "pricing:DescribeServices"
            ],
            "Resource": "*"
        }
    ]
}
```

## 🧪 Testing

The suite is offline: `tests/conftest.py` hides AWS and GitHub credentials, so nothing
reaches a real account. It runs on every push and pull request
(`.github/workflows/tests.yml`).

```bash
make test        # all offline tests
make test-all    # also the live ones (uses your AWS and GitHub configuration)
```

Tested with strands-agents 1.69, bedrock-agentcore 1.30, mcp 2.3 and boto3 1.44 on
Python 3.12. The offline suite also passes on Python 3.10.

## 🤝 Contributing

This is a demonstration project from an AWS Community Day talk. The architecture shows how to combine:
- **Modern Python practices** with industry standards
- **Strands SDK** for AI orchestration
- **Official AWS MCP Servers** for real-time data
- **Bedrock Agent Core** for sophisticated reasoning
- **Clean architecture** for maintainable DevOps operations

## 📋 Requirements

- **Python 3.10+**
- **Strands Agents SDK** (open source, installed by `make setup`)
- **AWS credentials** with Bedrock model access, or Docker + Ollama for local mode
- **uv package manager**

## 📚 Additional Documentation

### **Usage & Configuration**
- 🎯 **[App Usage](docs/APP_USAGE.md)** - Detailed usage examples, tool categories, and advanced workflows
- 🌍 **[Environment Variables](docs/ENVIRONMENT_VARIABLES.md)** - Complete configuration guide for all environment variables
- 🔒 **[Safety Guidelines](docs/SAFETY_GUIDELINES.md)** - Critical security measures and safety protocols for production use

### **Deployment & Operations**
- 🚀 **[AgentCore Deployment Guide](docs/AGENTCORE_DEPLOYMENT_GUIDE.md)** - Step-by-step Bedrock AgentCore deployment with safety measures
- ✅ **[Deployment Checklist](docs/DEPLOYMENT_CHECKLIST.md)** - Production deployment verification checklist
- 📄 **[Document Generation](docs/DOCUMENT_GENERATION.md)** - Automatic report generation and file organization

### **Analysis & Integration**
- 🛡️ **[AWS Security Analysis](docs/AWS_SECURITY_ANALYSIS.md)** - Real-time security analysis using AWS Security Hub, Config, and Inspector
- 🏗️ **[Terraform Analysis](docs/TERRAFORM_ANALYSIS.md)** - Comprehensive Terraform project analysis and optimization
- 📦 **[CDK Analysis](docs/CDK_ANALYSIS.md)** - AWS Cloud Development Kit project analysis and cost optimization
- 🐙 **[GitHub MCP Integration](docs/GITHUB_MCP_INTEGRATION.md)** - Complete GitHub integration for PR automation and repository management
- 🔧 **[GitHub MCP Quick Reference](docs/GITHUB_MCP_QUICK_REFERENCE.md)** - Essential commands and quick setup for GitHub MCP server

### **Demos & Examples**
- 📁 **[Demos](docs/demos/)** - Interactive demo scripts and examples for testing agent capabilities

---

## 👥 Authors

- **David Petrocelli** — [github.com/dpetrocelli](https://github.com/dpetrocelli) · [dpetrocelli.dev](https://dpetrocelli.dev)
- **Facundo Creus** — [github.com/fakush](https://github.com/fakush)

## 📄 License

Released under the [MIT License](LICENSE). Copyright (c) 2025 David Petrocelli and Facundo Creus.
