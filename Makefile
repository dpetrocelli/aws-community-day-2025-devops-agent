# AWS DevOps Agent - Consolidated Makefile
# Simplified and consolidated commands

SHELL := /bin/bash

.PHONY: help run dev setup clean test test-all local-up local-seed local-check local-demo local-run local-down local-status

# -----------------------------------------------------------------------------
# Local mode (no AWS account): emulator in Docker + local Ollama model
# -----------------------------------------------------------------------------
EMULATOR ?= moto
LOCAL_AWS_PORT ?= 4566
OLLAMA_HOST ?= http://localhost:11434
OLLAMA_MODEL ?= qwen3:8b
LOCAL_QUERY ?= List the unused resources in us-east-1: unattached EBS volumes, unassociated Elastic IPs and stopped EC2 instances. Give the resource IDs and the estimated monthly waste.
# Fake credentials + endpoint override: nothing in local mode can reach real AWS
LOCAL_ENV = env -u AWS_PROFILE -u AWS_SESSION_TOKEN \
	AWS_ENDPOINT_URL=http://localhost:$(LOCAL_AWS_PORT) \
	AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test \
	AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 \
	AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_EC2_METADATA_DISABLED=true \
	MCP_DISABLED=$(if $(LOCAL_MCP),,true) \
	MODEL_PROVIDER=ollama OLLAMA_HOST=$(OLLAMA_HOST) OLLAMA_MODEL=$(OLLAMA_MODEL) \
	PYTHONPATH=src

# Default target
# The help text uses \033 colour escapes, which bash's echo prints literally: run it with sh
help: SHELL := /bin/sh
help: ## Show this help message
	@echo "🚀 AWS DevOps Agent - Available Commands"
	@echo "========================================"
	@echo ""
	@echo "🎯 MAIN COMMANDS"
	@echo "=================="
	@echo "\033[36mrun\033[0m                  Run the agent (interactive mode) - MAIN COMMAND"
	@echo "\033[36mdev\033[0m                  Run in demo mode"
	@echo "\033[36mquery\033[0m                Run a single query (usage: make query QUERY=\"your query\")"
	@echo "                     Write actions (pull request, push, deploy) need AGENT_CONFIRM=yes"
	@echo "\033[36mrun-no-account-selection\033[0m Run the agent without interactive account selection"
	@echo ""
	@echo "🔧 SETUP & INSTALLATION"
	@echo "========================="
	@echo "\033[36msetup\033[0m                Complete setup: create venv, install deps, install MCP servers, install AgentCore"
	@echo "\033[36minstall\033[0m              Install dependencies (alias for setup)"
	@echo "\033[36mclean\033[0m                Clean up temporary files and virtual environment"
	@echo "\033[36mstatus\033[0m               Show project status"
	@echo ""
	@echo "🔌 MCP SERVER MANAGEMENT"
	@echo "========================="
	@echo "\033[36mmcp-check\033[0m            Check if MCP servers are installed (AWS + GitHub)"
	@echo "\033[36mmcp-install\033[0m          Install AWS MCP servers + GitHub MCP server from source"
	@echo "\033[36mmcp-run\033[0m              Run MCP servers directly (development)"
	@echo "\033[36mmcp-stop\033[0m             Stop all running MCP servers"
	@echo "\033[36mmcp-test\033[0m             Test MCP server connections"
	@echo ""
	@echo "🧰 LOCAL MODE (no AWS account needed)"
	@echo "======================================"
	@echo "\033[36mlocal-up\033[0m             Start the AWS emulator in Docker (EMULATOR=moto|floci|ministack)"
	@echo "\033[36mlocal-seed\033[0m           Create demo resources in the emulator"
	@echo "\033[36mlocal-demo\033[0m           Run one query with a local Ollama model (OLLAMA_MODEL=..., LOCAL_QUERY=...)"
	@echo "\033[36mlocal-run\033[0m            Interactive agent against the emulator + Ollama"
	@echo "\033[36mlocal-down\033[0m           Stop and remove the emulator"
	@echo ""
	@echo "🧪 TESTING & DEVELOPMENT"
	@echo "========================="
	@echo "\033[36mtest\033[0m                 Run all offline tests (no AWS account, no network)"
	@echo "\033[36mtest-terraform\033[0m       Run Terraform tests"
	@echo "\033[36mtest-integration\033[0m     Run integration tests (requires GitHub config)"
	@echo "\033[36mtest-github\033[0m          Run GitHub integration tests (requires GitHub config)"
	@echo "\033[36mtest-complete-workflow\033[0m Run complete workflow test (requires GitHub config)"
	@echo "\033[36mgithub-test-connectivity\033[0m Test GitHub repository connectivity (usage: make github-test-connectivity REPO=owner/repo)"
	@echo "\033[36mformat\033[0m               Format code"
	@echo ""
	@echo "🚀 AGENTCORE DEPLOYMENT"
	@echo "========================"
	@echo "\033[36magentcore-build\033[0m       Build the AgentCore Runtime image (local, no AWS)"
	@echo "\033[36magentcore-test-local\033[0m  Run the image with Ollama + emulator, call /ping and /invocations (no AWS)"
	@echo "\033[36magentcore-run-local\033[0m   Start the local runtime and leave it running"
	@echo "\033[36magentcore-test\033[0m        Call /ping and /invocations on the local runtime"
	@echo "\033[36magentcore-logs\033[0m        Logs of the local runtime"
	@echo "\033[36magentcore-stop-local\033[0m  Stop the local runtime"
	@echo "\033[36magentcore-env\033[0m         Create deployment/bedrock/.env (ENV=dev|prod|staging)"
	@echo "\033[36magentcore-deploy\033[0m      REAL AWS (costs money): push to ECR, create/update the runtime"
	@echo "\033[36magentcore-status\033[0m      REAL AWS: status of the deployed runtime"
	@echo "\033[36magentcore-invoke\033[0m      REAL AWS: invoke the deployed runtime"
	@echo "\033[36magentcore-destroy\033[0m     REAL AWS: delete the runtime, its logs, the ECR repo and the role"
	@echo ""
	@echo "📚 EXAMPLES & DEMOS"
	@echo "===================="
	@echo "\033[36mexample\033[0m              Run example (usage: make example TYPE=cost|terraform|terraform-validate|cdk|compliance|security|multi-account|report|pr|data-sources|github)"
	@echo ""
	@echo "💡 Quick Start: make setup && make run"
	@echo "🔧 AgentCore (local, no AWS): make agentcore-test-local"
	@echo "📚 Examples: make example TYPE=cost"
	@echo ""
	@echo "ℹ️  Legacy commands (agentcore-env-dev, agentcore-env-prod, etc.) are still available"
	@echo "   but use the new consolidated commands above for better experience"

# =============================================================================
# MAIN COMMANDS
# =============================================================================

run: ## Run the agent (interactive mode) - MAIN COMMAND
	@echo "🚀 Starting AWS DevOps Agent..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		echo "✅ Using virtual environment: .venv"; \
		PYTHONPATH=src python main.py --mode interactive; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

run-no-account-selection: ## Run the agent without interactive account selection
	@echo "🚀 Starting AWS DevOps Agent (no account selection)..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		echo "✅ Using virtual environment: .venv"; \
		PYTHONPATH=src python main.py --mode interactive --no-account-selection; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

dev: ## Run in demo mode
	@echo "🎭 Starting AWS DevOps Agent in demo mode..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		PYTHONPATH=src python main.py --mode demo; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

query: ## Run a single query (usage: make query QUERY="your query")
	@if [ -z "$(QUERY)" ]; then \
		echo "❌ Please provide a query: make query QUERY='your query'"; \
		exit 1; \
	fi
	@echo "🔍 Running query: $(QUERY)"
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		PYTHONPATH=src python main.py --query "$(QUERY)"; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

# =============================================================================
# SETUP & INSTALLATION
# =============================================================================

setup: ## Complete setup: create venv, install deps, install MCP servers, install AgentCore
	@echo "🔧 Setting up AWS DevOps Agent..."
	@echo "1️⃣ Creating virtual environment..."
	python3 -m venv .venv
	@echo "2️⃣ Installing dependencies..."
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt
	.venv/bin/pip install -r requirements_dev.txt
	.venv/bin/pip install bedrock-agentcore
	@echo "3️⃣ Installing MCP servers (AWS + GitHub)..."
	@$(MAKE) mcp-install
	@echo "✅ Setup complete!"
	@echo "💡 Run 'source .venv/bin/activate' then 'make run'"
	@echo "🚀 For AgentCore deployment: 'make agentcore-configure' then 'make agentcore-deploy'"

install: setup ## Install dependencies (alias for setup)

# =============================================================================
# MCP SERVER MANAGEMENT
# =============================================================================

mcp-check: ## Check if MCP servers are installed (AWS + GitHub)
	@echo "🔌 Checking MCP servers..."
	@echo ""
	@if command -v uv >/dev/null 2>&1; then \
		echo "✅ uv is available"; \
		echo ""; \
		echo "Checking installed AWS MCP servers:"; \
		uv tool list 2>/dev/null | grep -E "(billing-cost-management|cloudwatch|aws-pricing|terraform|dynamodb)" || echo "❌ No AWS MCP servers found"; \
		echo ""; \
		echo "🔍 Checking GitHub MCP Server status:"; \
		if [ -f github-mcp-server/github-mcp-server ]; then \
			echo "✅ GitHub MCP Server binary available at github-mcp-server/github-mcp-server"; \
			if [ -x github-mcp-server/github-mcp-server ]; then \
				echo "✅ GitHub MCP Server binary is executable"; \
			else \
				echo "⚠️  GitHub MCP Server binary is not executable (run: chmod +x github-mcp-server/github-mcp-server)"; \
			fi; \
		else \
			echo "❌ GitHub MCP Server binary not found"; \
		fi; \
		echo ""; \
		echo "🔑 Checking GitHub configuration:"; \
		if [ -f src/aws_devops_agent/config/.env ]; then \
			if grep -q "GITHUB_PERSONAL_ACCESS_TOKEN=" src/aws_devops_agent/config/.env; then \
				echo "✅ GitHub token found in config file"; \
			else \
				echo "❌ GitHub token not found in config file"; \
			fi; \
		else \
			echo "❌ Config file not found at src/aws_devops_agent/config/.env"; \
		fi; \
		if [ -n "$$GITHUB_PERSONAL_ACCESS_TOKEN" ]; then \
			echo "✅ GitHub token found in environment variables"; \
		else \
			echo "⚠️  GitHub token not found in environment variables"; \
		fi; \
	else \
		echo "❌ uv not available. Install with: curl -LsSf https://astral.sh/uv/install.sh \| sh"; \
	fi

mcp-install: ## Install AWS MCP servers and GitHub MCP server
	@echo "🔌 Installing MCP servers (AWS + GitHub)..."
	@if command -v uv >/dev/null 2>&1; then \
		echo "Installing billing-cost-management-mcp-server (replaces cost-explorer-mcp-server)..."; \
		uv tool install awslabs.billing-cost-management-mcp-server@latest || echo "⚠️  Failed to install billing-cost-management-mcp-server"; \
		echo "Installing cloudwatch-mcp-server..."; \
		uv tool install awslabs.cloudwatch-mcp-server@latest || echo "⚠️  Failed to install cloudwatch-mcp-server"; \
		echo "Installing aws-pricing-mcp-server..."; \
		uv tool install awslabs.aws-pricing-mcp-server@latest || echo "⚠️  Failed to install aws-pricing-mcp-server"; \
		echo "ℹ️  awslabs.terraform-mcp-server was retired (see hashicorp/terraform-mcp-server); skipping"; \
		echo "Installing dynamodb-mcp-server..."; \
		uv tool install awslabs.dynamodb-mcp-server@latest || echo "⚠️  Failed to install dynamodb-mcp-server"; \
		echo ""; \
		echo "🐙 Installing GitHub MCP Server from source..."; \
		if [ -f src/aws_devops_agent/config/.env ]; then \
			. src/aws_devops_agent/config/.env; \
			if [ -n "$$GITHUB_PERSONAL_ACCESS_TOKEN" ] && command -v go >/dev/null 2>&1; then \
				if [ ! -d "./github-mcp-server" ]; then \
					echo "📥 Cloning GitHub MCP Server repository..."; \
					git clone https://github.com/github/github-mcp-server.git; \
				fi; \
				echo "🔨 Building GitHub MCP Server..."; \
				cd github-mcp-server/cmd/github-mcp-server && go build -o ../../github-mcp-server; \
				chmod +x ../../github-mcp-server; \
				echo "✅ GitHub MCP Server built successfully"; \
			else \
				echo "⚠️  GitHub MCP Server skipped - requires Go and GITHUB_PERSONAL_ACCESS_TOKEN in .env"; \
			fi; \
		else \
			echo "⚠️  GitHub MCP Server skipped - configuration file not found"; \
		fi; \
		echo ""; \
		echo "✅ MCP installation completed"; \
		echo "💡 Run 'make mcp-check' to verify installation"; \
	else \
		echo "❌ uv not available. Install with: curl -LsSf https://astral.sh/uv/install.sh \| sh"; \
		exit 1; \
	fi

mcp-run: ## Run MCP servers directly (development)
	@echo "🚀 Running MCP servers directly (AWS + GitHub)..."
	@if command -v uvx >/dev/null 2>&1; then \
		echo "Starting cost-explorer-mcp-server..."; \
		uvx awslabs.billing-cost-management-mcp-server@latest & \
		echo "Starting cloudwatch-mcp-server..."; \
		uvx awslabs.cloudwatch-mcp-server@latest & \
		echo "Starting aws-pricing-mcp-server..."; \
		uvx awslabs.aws-pricing-mcp-server@latest & \
		echo "Starting dynamodb-mcp-server..."; \
		uvx awslabs.dynamodb-mcp-server@latest & \
		echo ""; \
		echo "🐙 Starting GitHub MCP Server..."; \
		if [ -f github-mcp-server/github-mcp-server ] && [ -f src/aws_devops_agent/config/.env ]; then \
			. src/aws_devops_agent/config/.env; \
			if [ -n "$$GITHUB_PERSONAL_ACCESS_TOKEN" ]; then \
				cd github-mcp-server && GITHUB_PERSONAL_ACCESS_TOKEN=$$GITHUB_PERSONAL_ACCESS_TOKEN ./github-mcp-server stdio & \
				cd ..; \
				echo "✅ GitHub MCP Server started"; \
			else \
				echo "⚠️  GitHub MCP Server not started - GITHUB_PERSONAL_ACCESS_TOKEN not found in .env"; \
			fi; \
		else \
			echo "⚠️  GitHub MCP Server not started - binary or .env file not found"; \
		fi; \
		echo ""; \
		echo "✅ MCP servers started in background"; \
		echo "💡 Use 'make mcp-stop' to stop all servers"; \
	else \
		echo "❌ uvx not available. Install with: curl -LsSf https://astral.sh/uv/install.sh \| sh"; \
		exit 1; \
	fi

mcp-stop: ## Stop all running MCP servers
	@echo "🛑 Stopping MCP servers..."
	@pkill -f "billing-cost-management-mcp-server" || true
	@pkill -f "cloudwatch-mcp-server" || true
	@pkill -f "aws-pricing-mcp-server" || true
	@pkill -f "terraform-mcp-server" || true
	@pkill -f "dynamodb-mcp-server" || true
	@pkill -f "github-mcp-server" || true
	@echo "✅ MCP servers stopped"

mcp-test: ## Test MCP server connections
	@echo "🧪 Testing MCP server connections..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		echo "🔌 Testing AWS MCP servers..."; \
		python tests/integration/test_mcp_integration.py; \
		echo ""; \
		echo "🐙 Testing GitHub MCP server..."; \
		if [ -f github-mcp-server/github-mcp-server ] && [ -f src/aws_devops_agent/config/.env ]; then \
			. src/aws_devops_agent/config/.env; \
			if [ -n "$$GITHUB_PERSONAL_ACCESS_TOKEN" ]; then \
				python scripts/test_github_connectivity.py octocat/Hello-World; \
			else \
				echo "⚠️  GitHub MCP test skipped - GITHUB_PERSONAL_ACCESS_TOKEN not found"; \
			fi; \
		else \
			echo "⚠️  GitHub MCP test skipped - binary or config not found"; \
		fi; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi


# =============================================================================
# DEVELOPMENT & TESTING
# =============================================================================

test: ## 🧪 Run every offline test suite (no AWS credentials or network needed)
	@echo "🧪 Running offline tests (unit, cdk, terraform, security, document generation)..."
	@if [ -f .venv/bin/python ]; then \
		.venv/bin/python -m pytest tests/ -q; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

test-terraform: ## 🏗️ Run Terraform tests
	@echo "🏗️ Running Terraform tests..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		PYTHONPATH=src python -m pytest tests/terraform/ -v; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

test-integration: ## 🔗 Run integration tests (requires GitHub config)
	@echo "🔗 Running integration tests..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		RUN_LIVE_TESTS=1 PYTHONPATH=src python -m pytest tests/integration/ -v || [ $$? -eq 2 ]; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

test-complete-workflow: ## 🚀 Run complete workflow test (requires GitHub config)
	@echo "🚀 Running complete workflow test..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		RUN_LIVE_TESTS=1 PYTHONPATH=src python -m pytest tests/integration/test_complete_workflow.py -v || [ $$? -eq 2 ]; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

test-github: ## 🐙 Run GitHub integration tests (requires GitHub config)
	@echo "🐙 Running GitHub integration tests..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		RUN_LIVE_TESTS=1 PYTHONPATH=src python -m pytest tests/integration/test_github_mcp.py -v; \
		EXIT_CODE=$$?; \
		if [ $$EXIT_CODE -eq 2 ]; then \
			echo "✅ GitHub tests skipped (no token configured)"; \
			exit 0; \
		else \
			exit $$EXIT_CODE; \
		fi; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

github-test-connectivity: ## 🔗 Test GitHub repository connectivity
	@echo "🔗 Testing GitHub repository connectivity..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		if [ -f src/aws_devops_agent/config/.env ]; then \
			. src/aws_devops_agent/config/.env; \
			if [ -n "$$GITHUB_PERSONAL_ACCESS_TOKEN" ]; then \
				python scripts/test_github_connectivity.py $(REPO); \
			else \
				echo "❌ GITHUB_PERSONAL_ACCESS_TOKEN not found in config"; \
			fi; \
		else \
			echo "❌ Config file not found at src/aws_devops_agent/config/.env"; \
		fi; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

test-all: ## 🧪 Run all tests including live ones (uses your AWS/GitHub configuration)
	@echo "🧪 Running all tests (offline + live integration)..."
	@if [ -f .venv/bin/python ]; then \
		RUN_LIVE_TESTS=1 .venv/bin/python -m pytest tests/ -v; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi

# =============================================================================
# LOCAL MODE - AWS emulator in Docker + local model through Ollama
# =============================================================================

local-up: ## Start the local AWS emulator (EMULATOR=moto|floci|ministack)
	@echo "🧰 Starting $(EMULATOR) on http://localhost:$(LOCAL_AWS_PORT)..."
	@LOCAL_AWS_PORT=$(LOCAL_AWS_PORT) docker compose --profile $(EMULATOR) up -d --wait || \
		{ echo "❌ Could not start $(EMULATOR). If port $(LOCAL_AWS_PORT) is taken, pick another one for every local-* command: make local-up LOCAL_AWS_PORT=4577"; exit 1; }
	@echo "✅ Emulator ready. Next: make local-seed"

local-seed: ## Create demo resources in the local emulator
	@if [ ! -f .venv/bin/python ]; then echo "❌ Virtual environment not found. Run 'make setup' first"; exit 1; fi
	@$(LOCAL_ENV) .venv/bin/python scripts/local/seed.py

local-check:
	@if [ ! -f .venv/bin/python ]; then echo "❌ Virtual environment not found. Run 'make setup' first"; exit 1; fi
	@curl -fsS -o /dev/null --max-time 5 http://localhost:$(LOCAL_AWS_PORT)/ || \
		{ echo "❌ No emulator on http://localhost:$(LOCAL_AWS_PORT). Run: make local-up && make local-seed"; exit 1; }
	@curl -fsS -o /dev/null --max-time 5 $(OLLAMA_HOST)/api/tags || \
		{ echo "❌ Ollama not reachable at $(OLLAMA_HOST). Install it from https://ollama.com and run: ollama serve"; exit 1; }
	@curl -fsS --max-time 5 $(OLLAMA_HOST)/api/tags | grep -q '"$(OLLAMA_MODEL)"' || \
		{ echo "❌ Model '$(OLLAMA_MODEL)' not found in Ollama. Run: ollama pull $(OLLAMA_MODEL)  (or pass OLLAMA_MODEL=<a tool-calling model you have>)"; exit 1; }
	@.venv/bin/python -c "import ollama" 2>/dev/null || \
		{ echo "❌ Python package 'ollama' missing. Run: .venv/bin/pip install ollama"; exit 1; }

local-demo: local-check ## Run one query against the emulator with a local Ollama model
	@echo "🧰 Local demo: $(EMULATOR) emulator + Ollama model $(OLLAMA_MODEL) (no AWS account involved)"
	@$(LOCAL_ENV) .venv/bin/python main.py --session-id new --no-account-selection --query "$(LOCAL_QUERY)"

local-run: local-check ## Interactive agent against the emulator with a local Ollama model
	@$(LOCAL_ENV) .venv/bin/python main.py --session-id new --no-account-selection --mode interactive

local-status: ## Show the local emulator containers
	@docker compose --profile moto --profile floci --profile ministack ps

local-down: ## Stop and remove the local emulator
	@docker compose --profile moto --profile floci --profile ministack down --remove-orphans --volumes
	@echo "✅ Local emulator stopped"

format: ## Format code
	@echo "🎨 Formatting code..."
	@if [ -f .venv/bin/activate ]; then \
		source .venv/bin/activate && \
		black src/ tests/ --line-length=100; \
		isort src/ tests/ --profile black; \
	else \
		echo "❌ Virtual environment not found. Run 'make setup' first"; \
		exit 1; \
	fi
	@echo "✅ Code formatted"

# =============================================================================
# AGENTCORE DEPLOYMENT
# =============================================================================
# Local (no AWS account, no cost): agentcore-build, agentcore-run-local,
#   agentcore-test-local, agentcore-test, agentcore-logs, agentcore-stop-local
# Real AWS account (costs money): agentcore-deploy, agentcore-status,
#   agentcore-invoke, agentcore-destroy
# See docs/AGENTCORE_DEPLOYMENT_GUIDE.md

AGENTCORE_IMAGE ?= aws-devops-agent:local
AGENTCORE_CONTAINER ?= aws-devops-agent-agentcore
AGENTCORE_PORT ?= 8080
AGENTCORE_PLATFORM ?= linux/arm64
AGENTCORE_PROMPT ?= List the unattached EBS volumes in us-east-1 with their IDs and sizes.
AGENTCORE_SESSION ?= local-session-0000000000000000000000001
# Inside the container "localhost" is the container itself: reach Ollama and the
# emulator on the host through host.docker.internal
AGENTCORE_OLLAMA_HOST = $(subst 127.0.0.1,host.docker.internal,$(subst localhost,host.docker.internal,$(OLLAMA_HOST)))
# Fake credentials + endpoint override: the local container cannot reach real AWS
AGENTCORE_LOCAL_ENV = \
	-e MODEL_PROVIDER=ollama -e OLLAMA_HOST=$(AGENTCORE_OLLAMA_HOST) -e OLLAMA_MODEL=$(OLLAMA_MODEL) \
	-e AWS_ENDPOINT_URL=http://host.docker.internal:$(LOCAL_AWS_PORT) \
	-e AWS_ACCESS_KEY_ID=test -e AWS_SECRET_ACCESS_KEY=test \
	-e AWS_REGION=us-east-1 -e AWS_DEFAULT_REGION=us-east-1 -e AWS_EC2_METADATA_DISABLED=true \
	-e MCP_DISABLED=true

.PHONY: agentcore-env agentcore-configure agentcore-validate agentcore-build agentcore-run-local \
	agentcore-test-local agentcore-test agentcore-logs agentcore-stop-local agentcore-deploy-verify \
	agentcore-deploy agentcore-status agentcore-invoke agentcore-destroy agentcore-rollback agentcore-monitor

agentcore-env: ## Create deployment/bedrock/.env (usage: make agentcore-env ENV=dev|prod|staging)
	@echo "🔧 Creating $(or $(ENV),dev) .env file..."
	@cd deployment/bedrock && \
	cp .env.example .env && \
	if [ "$(ENV)" = "prod" ]; then \
		sed -i.bak 's/LOG_LEVEL=INFO/LOG_LEVEL=WARNING/' .env; \
	elif [ "$(ENV)" = "staging" ]; then \
		true; \
	else \
		sed -i.bak 's/DEBUG_MODE=false/DEBUG_MODE=true/' .env && \
		sed -i.bak 's/LOG_LEVEL=INFO/LOG_LEVEL=DEBUG/' .env; \
	fi; \
	rm -f .env.bak; \
	echo "✅ $(or $(ENV),dev) .env file created at deployment/bedrock/.env"

agentcore-configure: ## Create deployment/bedrock/.env if missing and show the runtime settings
	@cd deployment/bedrock && \
	if [ ! -f .env ]; then cp .env.example .env; echo "✅ Created deployment/bedrock/.env - customize it"; \
	else echo "✅ deployment/bedrock/.env already exists"; fi
	@echo "  - Entrypoint: deployment/bedrock/app.py (BedrockAgentCoreApp, POST /invocations, GET /ping)"
	@echo "  - Image:      deployment/bedrock/Dockerfile ($(AGENTCORE_PLATFORM), port 8080)"
	@echo "  - Deploy:     deployment/bedrock/deploy.sh (needs a real AWS account)"

agentcore-validate: ## Validate environment configuration
	@echo "🔍 Validating environment configuration..."
	@python3 scripts/validate_env.py

agentcore-build: ## Build the AgentCore Runtime image (local, no AWS)
	@echo "🐳 Building $(AGENTCORE_IMAGE) for $(AGENTCORE_PLATFORM)..."
	docker buildx build --platform $(AGENTCORE_PLATFORM) -f deployment/bedrock/Dockerfile -t $(AGENTCORE_IMAGE) --load .
	@echo "✅ Image built: $(AGENTCORE_IMAGE)"

agentcore-run-local: ## Start the image locally with Ollama + the AWS emulator (no AWS account)
	@docker image inspect $(AGENTCORE_IMAGE) >/dev/null 2>&1 || $(MAKE) agentcore-build
	@curl -sf $(OLLAMA_HOST)/api/tags >/dev/null || \
		{ echo "❌ No Ollama on $(OLLAMA_HOST). Start it and pull a model: ollama pull $(OLLAMA_MODEL)"; exit 1; }
	@curl -sf -o /dev/null http://localhost:$(LOCAL_AWS_PORT)/ || \
		echo "⚠️  No AWS emulator on http://localhost:$(LOCAL_AWS_PORT): AWS tools will fail. Run: make local-up && make local-seed"
	@docker rm -f $(AGENTCORE_CONTAINER) >/dev/null 2>&1 || true
	@docker run -d --name $(AGENTCORE_CONTAINER) --platform $(AGENTCORE_PLATFORM) \
		--add-host=host.docker.internal:host-gateway \
		-p 127.0.0.1:$(AGENTCORE_PORT):8080 $(AGENTCORE_LOCAL_ENV) $(AGENTCORE_IMAGE) >/dev/null
	@echo "⏳ Waiting for GET /ping on http://localhost:$(AGENTCORE_PORT) ..."
	@for i in $$(seq 1 60); do \
		curl -sf http://localhost:$(AGENTCORE_PORT)/ping >/dev/null && { echo "✅ Runtime up (model $(OLLAMA_MODEL) via Ollama)"; exit 0; }; \
		docker ps -q -f name=^$(AGENTCORE_CONTAINER)$$ | grep -q . || break; \
		sleep 1; \
	done; \
	echo "❌ Runtime did not start. Logs:"; docker logs --tail 40 $(AGENTCORE_CONTAINER); exit 1

agentcore-test: ## Call /ping and /invocations on the local runtime (AGENTCORE_PROMPT="...")
	@echo "🏥 GET /ping"
	@curl -sf http://localhost:$(AGENTCORE_PORT)/ping || { echo "❌ Runtime not running. Start it with: make agentcore-run-local"; exit 1; }
	@echo ""
	@echo "🧪 POST /invocations: $(AGENTCORE_PROMPT)"
	@python3 -c 'import json,sys; print(json.dumps({"prompt": sys.argv[1]}))' "$(AGENTCORE_PROMPT)" | \
		curl -sf --max-time 900 -X POST http://localhost:$(AGENTCORE_PORT)/invocations \
		-H "Content-Type: application/json" \
		-H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: $(AGENTCORE_SESSION)" \
		-d @- | python3 -c 'import json,sys; r=json.load(sys.stdin); print(json.dumps(r, indent=2, ensure_ascii=False)); sys.exit(0 if r.get("status") == "success" else 1)'

agentcore-test-local: agentcore-run-local ## Build if needed, run locally, call /ping and /invocations, stop (KEEP=1 leaves it running)
	@$(MAKE) --no-print-directory agentcore-test; rc=$$?; \
	if [ -z "$(KEEP)" ]; then docker rm -f $(AGENTCORE_CONTAINER) >/dev/null 2>&1; echo "🛑 Local runtime stopped"; fi; \
	if [ $$rc -eq 0 ]; then echo "✅ AgentCore local test passed"; else echo "❌ AgentCore local test failed"; fi; exit $$rc

agentcore-logs: ## Show the logs of the local runtime container
	@docker logs --tail $(or $(TAIL),100) $(AGENTCORE_CONTAINER)

agentcore-stop-local: ## Stop the local runtime container
	@docker rm -f $(AGENTCORE_CONTAINER) >/dev/null 2>&1 && echo "🛑 Local runtime stopped" || echo "No local runtime running"

agentcore-deploy-verify: ## Human verification before a real deployment
	@echo "🔒 DEPLOYMENT VERIFICATION REQUIRED"
	@echo "=================================="
	@echo "⚠️  This deploys to a REAL AWS account and costs money (ECR, AgentCore Runtime, Bedrock tokens)"
	@echo ""
	@echo "  - Region:  $${AWS_REGION:-$$(aws configure get region 2>/dev/null || echo 'us-east-1')}"
	@echo "  - Account: $$(aws sts get-caller-identity --query Account --output text 2>/dev/null || echo 'Not configured')"
	@echo "  - Role:    $${AGENTCORE_ROLE_ARN:-created by deploy.sh}"
	@echo ""
	@read -p "❓ Are you authorized to deploy to this account? (yes/no): " auth_confirm; \
	if [ "$$auth_confirm" != "yes" ]; then echo "❌ Deployment aborted - unauthorized"; exit 1; fi
	@read -p "❓ Did 'make agentcore-test-local' pass? (yes/no): " config_confirm; \
	if [ "$$config_confirm" != "yes" ]; then echo "❌ Deployment aborted - test locally first"; exit 1; fi
	@read -p "❓ Proceed with the deployment? (yes/no): " final_confirm; \
	if [ "$$final_confirm" != "yes" ]; then echo "❌ Deployment aborted"; exit 1; fi
	@echo "✅ All verifications passed - proceeding with deployment"

agentcore-deploy: agentcore-deploy-verify ## REAL AWS: push the image to ECR and create/update the AgentCore runtime
	@./deployment/bedrock/deploy.sh deploy
	@echo "💡 Run 'make agentcore-status' until the status is READY, then 'make agentcore-invoke'"

agentcore-status: ## REAL AWS: status of the deployed runtime
	@./deployment/bedrock/deploy.sh status

agentcore-invoke: ## REAL AWS: invoke the deployed runtime (AGENTCORE_PROMPT="...")
	@./deployment/bedrock/deploy.sh invoke "$(AGENTCORE_PROMPT)"

agentcore-destroy: ## REAL AWS: delete the runtime, its logs, the ECR repo and the role
	@read -p "❓ Delete the AgentCore runtime in the current AWS account? (yes/no): " c; \
	if [ "$$c" != "yes" ]; then echo "❌ Aborted"; exit 1; fi
	@./deployment/bedrock/deploy.sh destroy

agentcore-rollback: agentcore-destroy ## REAL AWS: alias of agentcore-destroy

agentcore-monitor: ## Local runtime: container state, /ping and recent logs
	@docker ps -a -f name=^$(AGENTCORE_CONTAINER)$$ --format '{{.Names}}  {{.Status}}  {{.Ports}}'
	@curl -sf http://localhost:$(AGENTCORE_PORT)/ping && echo "" || echo "❌ /ping not answering"
	@docker logs --tail 20 $(AGENTCORE_CONTAINER) 2>&1 || true

# =============================================================================
# UTILITIES
# =============================================================================

clean: ## Clean up temporary files and virtual environment
	@echo "🧹 Cleaning up..."
	find . -type f -name "*.pyc" -delete
	find . -type d -name "__pycache__" -delete
	find . -type f -name "*.pyo" -delete
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	rm -rf .venv/
	@echo "✅ Cleanup complete"

status: ## Show project status
	@echo "📊 AWS DevOps Agent - Project Status"
	@echo "===================================="
	@echo ""
	@if [ -f .venv/bin/activate ]; then \
		echo "✅ Virtual environment: .venv/"; \
	else \
		echo "❌ Virtual environment: Not created"; \
	fi
	@if [ -n "$$VIRTUAL_ENV" ]; then \
		echo "✅ Virtual environment: Active ($$VIRTUAL_ENV)"; \
	else \
		echo "⚠️  Virtual environment: Not active"; \
	fi
	@echo ""
	@echo "🔌 MCP Servers:"
	@if command -v uv >/dev/null 2>&1; then \
		uv tool list 2>/dev/null | grep -E "(billing-cost-management|cloudwatch|aws-pricing)" >/dev/null && echo "✅ AWS MCP servers installed" || echo "❌ AWS MCP servers not installed"; \
	else \
		echo "❌ uv not available (needed for MCP servers)"; \
	fi
	@echo ""
	@echo "🏗️  Infrastructure Tools:"
	@if command -v terraform >/dev/null 2>&1; then \
		echo "✅ Terraform CLI: $(shell terraform version -json | jq -r '.terraform_version' 2>/dev/null || echo 'Available')"; \
	else \
		echo "❌ Terraform CLI: Not installed (optional for Terraform analysis)"; \
	fi
	@if command -v cdk >/dev/null 2>&1; then \
		echo "✅ AWS CDK CLI: $(shell cdk --version 2>/dev/null || echo 'Available')"; \
	else \
		echo "❌ AWS CDK CLI: Not installed (optional for CDK analysis)"; \
	fi
	@echo ""
	@echo "📁 Project Structure:"
	@find . -type d -not -path "./.git*" -not -path "./bkp*" -not -path "./__pycache__*" | head -8
	@echo ""
	@echo "🐍 Python Files: $(shell find . -name "*.py" -not -path "./bkp*" -not -path "./.git*" | wc -l | tr -d ' ')"

# =============================================================================
# EXAMPLES (Consolidated)
# =============================================================================

# The same prompts work without an AWS account through local mode:
#   make local-demo LOCAL_QUERY="<the query below>"
TERRAFORM_DEMO ?= examples/terraform-demo
CDK_DEMO ?= examples/cdk-demo
PR_REPO ?= your-org/your-repo
EXAMPLE_TYPES = cost, iac, terraform, terraform-validate, cdk, compliance, security, multi-account, report, pr, data-sources, github

example: ## Run example (usage: make example TYPE=cost|iac|terraform|terraform-validate|cdk|compliance|security|multi-account|report|pr|data-sources|github)
	@if [ -z "$(TYPE)" ]; then \
		echo "❌ Please provide example type: make example TYPE=cost"; \
		echo "Available types: $(EXAMPLE_TYPES)"; \
		exit 1; \
	fi
	@case "$(TYPE)" in \
		cost) \
			echo "💰 Running cost analysis example..."; \
			$(MAKE) --no-print-directory query QUERY="Analyze my AWS costs for the last 30 days"; \
			;; \
		iac|terraform) \
			echo "🏗️ Running Terraform analysis example ($(TERRAFORM_DEMO))..."; \
			$(MAKE) --no-print-directory query QUERY="Analyze my Terraform project in $(TERRAFORM_DEMO) for cost optimization and security issues"; \
			;; \
		terraform-validate) \
			echo "🏗️ Running Terraform validation example ($(TERRAFORM_DEMO))..."; \
			$(MAKE) --no-print-directory query QUERY="Validate my Terraform configuration in $(TERRAFORM_DEMO)"; \
			;; \
		cdk) \
			echo "🏗️ Running CDK report example ($(CDK_DEMO))..."; \
			$(MAKE) --no-print-directory query QUERY="Generate a CDK optimization report for my project in $(CDK_DEMO)"; \
			;; \
		compliance) \
			echo "🔒 Running compliance check example..."; \
			$(MAKE) --no-print-directory query QUERY="Check my AWS infrastructure for SOC2 compliance"; \
			;; \
		security) \
			echo "🛡️ Running AWS security analysis example..."; \
			PYTHONPATH=src .venv/bin/python docs/demos/demo_aws_security_analysis.py; \
			;; \
		multi-account) \
			echo "🌐 Running multi-account report example..."; \
			$(MAKE) --no-print-directory query QUERY="Generate a multi-account cost report for my organization"; \
			;; \
		report) \
			echo "📄 Running document generation example..."; \
			$(MAKE) --no-print-directory query QUERY="Generate a cost analysis report for my AWS infrastructure"; \
			;; \
		pr) \
			echo "🐙 Running pull request example as a DRY RUN (nothing is sent to GitHub)..."; \
			GITHUB_DRY_RUN=true AGENT_CONFIRM=yes $(MAKE) --no-print-directory query \
				QUERY="Create a pull request in $(PR_REPO) with security improvements for the Terraform project in $(TERRAFORM_DEMO)"; \
			;; \
		data-sources) \
			echo "📊 Running data sources focused demo..."; \
			PYTHONPATH=src .venv/bin/python docs/demos/demo_data_sources_simple.py; \
			;; \
		github) \
			echo "🐙 Running GitHub integration example..."; \
			$(MAKE) --no-print-directory github-test-connectivity REPO=octocat/Hello-World; \
			;; \
		*) \
			echo "❌ Unknown example type: $(TYPE)"; \
			echo "Available types: $(EXAMPLE_TYPES)"; \
			exit 1; \
			;; \
	esac

# Legacy aliases for backward compatibility
deploy: agentcore-deploy ## Deploy to Bedrock Agent Core (legacy - use agentcore-deploy)
agentcore-install: setup ## Install the AgentCore SDK (legacy - use setup)
agentcore-env-dev: ## Create development .env file (legacy - use agentcore-env ENV=dev)
	@$(MAKE) agentcore-env ENV=dev
agentcore-env-prod: ## Create production .env file (legacy - use agentcore-env ENV=prod)
	@$(MAKE) agentcore-env ENV=prod
agentcore-env-staging: ## Create staging .env file (legacy - use agentcore-env ENV=staging)
	@$(MAKE) agentcore-env ENV=staging
agentcore-health: ## GET /ping on the local runtime (legacy - use agentcore-test)
	@curl -sf http://localhost:$(AGENTCORE_PORT)/ping && echo "" || echo "❌ /ping failed - start the runtime with: make agentcore-run-local"
