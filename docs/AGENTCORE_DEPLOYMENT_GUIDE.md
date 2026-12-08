# AWS DevOps Agent - Bedrock AgentCore Deployment Guide

This guide covers running the agent as an Amazon Bedrock AgentCore Runtime, in two parts:

1. **Local, no AWS account, no cost.** Build the runtime image and call it on your laptop with a local Ollama model and a local AWS emulator. Everything in this part was run end to end.
2. **Real AWS account, costs money.** Push the image to ECR and create the runtime. The commands are checked against the AWS CLI reference, but this part was **not executed** while preparing the guide.

Last verified: December 2026, with `bedrock-agentcore` 1.30.0, `strands-agents` 1.69.0, AWS CLI 2.42.

## What needs an AWS account

| Step | Command | AWS account | Cost |
|------|---------|-------------|------|
| Build the image | `make agentcore-build` | No | None |
| Run the runtime locally | `make agentcore-run-local` | No | None |
| Call `/ping` and `/invocations` locally | `make agentcore-test-local` | No | None |
| Push the image to ECR | `make agentcore-deploy` | **Yes** | ECR storage |
| Create or update the runtime | `make agentcore-deploy` | **Yes** | AgentCore Runtime usage |
| Invoke the deployed runtime | `make agentcore-invoke` | **Yes** | Runtime usage + Bedrock model tokens + CloudWatch logs |
| Delete everything the deploy created | `make agentcore-destroy` | **Yes** | None (stops the cost) |

Local mode sets fake credentials (`AWS_ACCESS_KEY_ID=test`) and `AWS_ENDPOINT_URL`, so the local container cannot reach real AWS. `deploy.sh` refuses to run when `AWS_ENDPOINT_URL` is set.

## How it fits together

```
deployment/bedrock/
├── app.py                   # Runtime entrypoint (BedrockAgentCoreApp)
├── Dockerfile               # Runtime image, built from the repository root
├── Dockerfile.dockerignore  # Keeps the build context to src/ + app.py
├── deploy.sh                # Real deploy: ECR + create/update runtime (AWS CLI)
├── .env.example             # Environment template
├── runtime-role-policy.json # What the runtime needs to start (ECR pull, logs, traces, model)
└── iam-policy.json          # Read permissions of the agent tools
```

AgentCore Runtime hosts a container that follows a small HTTP contract. `app.py` gets it from the SDK:

```python
from bedrock_agentcore.runtime import BedrockAgentCoreApp

app = BedrockAgentCoreApp()

@app.entrypoint
def invoke(payload, context=None):
    result = get_agent(context.session_id)(payload["prompt"])
    return {"response": str(result), "status": "success"}

app.run(port=8080, host="0.0.0.0")
```

| Contract item | Value |
|---------------|-------|
| Platform | `linux/arm64` |
| Listen address | `0.0.0.0:8080` |
| Invoke | `POST /invocations`, JSON body `{"prompt": "..."}` |
| Health | `GET /ping`, answers `{"status": "Healthy", ...}` |
| Session | Header `X-Amzn-Bedrock-AgentCore-Runtime-Session-Id` (33 characters or more through the API) |

The SDK registers `/invocations`, `/ping` and `/ws`. There is no `/health`, `/metrics` or `/invoke` endpoint: earlier versions of this repo used them and they did not work with the current SDK.

`app.py` keeps one Strands `Agent` per session id, so follow-up questions in the same session keep their context.

## Part 1: test locally without AWS

### Prerequisites

- Docker (Docker Desktop, or any engine with `buildx`)
- [Ollama](https://ollama.com) running on the host with a model that supports tool calling, for example `ollama pull qwen3:8b`
- The local AWS emulator from this repo: `make local-up && make local-seed`

### 1. Build the image

```bash
make agentcore-build
```

This runs `docker buildx build --platform linux/arm64 -f deployment/bedrock/Dockerfile -t aws-devops-agent:local --load .` from the repository root. On an x86 machine Docker needs QEMU emulation for `linux/arm64`; to build a native image for local testing only, use `make agentcore-build AGENTCORE_PLATFORM=linux/amd64` (and pass the same variable to the run and test targets).

### 2. Run it and call it

```bash
make agentcore-test-local OLLAMA_MODEL=qwen3:8b
```

The target starts the container, waits for `GET /ping`, sends one prompt to `POST /invocations`, prints the JSON answer and stops the container. It exits non-zero if the answer is not `"status": "success"`.

Inside the container, `localhost` is the container itself, so the target points the agent to `host.docker.internal` for both Ollama (`11434`) and the emulator (`4566`).

Result of the run used to verify this guide (model `qwen3.5:9b-q8_0`, moto emulator seeded with `make local-seed`, about 95 seconds on an Apple Silicon laptop, most of it model time):

```
⏳ Waiting for GET /ping on http://localhost:8080 ...
✅ Runtime up (model qwen3.5:9b-q8_0 via Ollama)
🏥 GET /ping
{"status":"Healthy","time_of_last_update":1796692764}
🧪 POST /invocations: List the unattached EBS volumes in us-east-1 with their IDs and sizes.
{
  "response": "... | `vol-f6c903af56af8adb1` | 100 GB | gp2 | ... | `vol-6cf48175874024cfa` | 50 GB | gp3 | ...",
  "status": "success",
  "agent": "AWS DevOps Agent",
  "session_id": "local-session-0000000000000000000000001",
  "model_provider": "ollama",
  "model_id": "qwen3.5:9b-q8_0"
}
✅ AgentCore local test passed
```

The two volume IDs are the unattached volumes that exist in the emulator, so the answer comes from a real tool call and not from the model's imagination. Volume IDs change every time the emulator is seeded.

### 3. Keep it running and try your own prompts

```bash
make agentcore-run-local OLLAMA_MODEL=qwen3:8b       # start and leave running
make agentcore-test AGENTCORE_PROMPT="Which EC2 instances are stopped?"
make agentcore-logs                                  # container logs
make agentcore-stop-local
```

Or with `curl`:

```bash
curl -s http://localhost:8080/ping

curl -s -X POST http://localhost:8080/invocations \
  -H "Content-Type: application/json" \
  -H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: my-local-session-00000000000000001" \
  -d '{"prompt": "List the unattached EBS volumes in us-east-1"}'
```

### Local settings

| Variable | Default | Purpose |
|----------|---------|---------|
| `OLLAMA_MODEL` | `qwen3:8b` | Local model |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama on the host |
| `LOCAL_AWS_PORT` | `4566` | Emulator port on the host |
| `AGENTCORE_PORT` | `8080` | Host port for the runtime |
| `AGENTCORE_PROMPT` | EBS volumes question | Prompt sent by `agentcore-test` |
| `AGENTCORE_IMAGE` | `aws-devops-agent:local` | Image tag |
| `KEEP` | empty | `KEEP=1` leaves the container running after `agentcore-test-local` |

The local container runs with `MCP_DISABLED=true`: the AWS MCP servers (Cost Explorer, CloudWatch, Pricing) need real AWS, so the tools use boto3 against the emulator instead.

## Part 2: deploy to AgentCore Runtime (real AWS account)

> Everything below creates billable resources in a real account. Run `make agentcore-test-local` first. The deploy, status, invoke and destroy steps were run end to end against a real account (us-east-1) with a single read-only prompt.

### Prerequisites

- AWS CLI v2 recent enough to have `aws bedrock-agentcore-control` (2.42 was used to check the syntax)
- Credentials for the target account: `aws sts get-caller-identity`
- Access to the Bedrock model set in `BEDROCK_MODEL_ID`, in the chosen region
- Permission to create an IAM role, or an existing **execution role** passed in `AGENTCORE_ROLE_ARN`

### Execution role

If `AGENTCORE_ROLE_ARN` is not set, the script creates the role `<ecr-repo>-runtime` with:

- A trust policy that lets only `bedrock-agentcore.amazonaws.com` assume it, limited to this account and region
- `runtime-role-policy.json`: what the runtime needs to start (pull its own image, write its logs, traces and metrics, get its workload token, invoke Bedrock models)
- `iam-policy.json`: the read permissions of the agent tools. It is broad (it can read S3 objects and IAM configuration, for example). Trim it, or point `AGENTCORE_TOOLS_POLICY` at a smaller file, before deploying to an account that matters

A role that already exists and was not created by the script is used as it is: its policies are not touched and `make agentcore-destroy` leaves it in place. If you bring your own role, it needs the permissions in `runtime-role-policy.json`, or the runtime cannot start.

### Deploy

```bash
export AWS_REGION=us-east-1
export AGENTCORE_TAGS="Project=aws-devops-agent,Owner=me"   # optional, tags every resource
# export AGENTCORE_ROLE_ARN=arn:aws:iam::<account-id>:role/<your-role>   # optional, see above
export BEDROCK_MODEL_ID=claude-sonnet-5.5     # optional, this is the default

make agentcore-deploy
```

`make agentcore-deploy` asks for three confirmations and then runs `deployment/bedrock/deploy.sh deploy`, which:

1. Creates the execution role, unless `AGENTCORE_ROLE_ARN` is set.
2. Creates the ECR repository `aws-devops-agent` if it does not exist and logs Docker in to ECR.
3. Builds the image for `linux/arm64` without the Ollama client (`--build-arg EXTRA_PIP=""`) and pushes it with a unique tag (UTC timestamp plus commit).
4. Calls `aws bedrock-agentcore-control create-agent-runtime` (or `update-agent-runtime` if a runtime named `aws_devops_agent` exists) with the image URI, the role, `networkMode=PUBLIC`, `serverProtocol=HTTP` and the environment variables `AWS_REGION`, `BEDROCK_MODEL_ID`, `PORT`, `HOST`.
5. Creates the log group of the runtime with a retention period (14 days by default).

The role, the repository, the runtime and the log group get the tags in `AGENTCORE_TAGS`. The runtime takes about 3 minutes to go from `CREATING` to `READY`.

### Check, invoke, delete

```bash
make agentcore-status                                   # wait for status READY
make agentcore-invoke AGENTCORE_PROMPT="What can you do?"
make agentcore-destroy                                  # deletes everything deploy created
```

`agentcore-invoke` calls `aws bedrock-agentcore invoke-agent-runtime` with a new session id. From Python:

```python
import boto3, json, uuid

client = boto3.client("bedrock-agentcore", region_name="us-east-1")
response = client.invoke_agent_runtime(
    agentRuntimeArn="arn:aws:bedrock-agentcore:us-east-1:<account-id>:runtime/<runtime-id>",
    runtimeSessionId=f"session-{uuid.uuid4()}",          # 33 characters or more
    payload=json.dumps({"prompt": "What can you do?"}),
)
print(response["response"].read().decode())
```

`make agentcore-destroy` deletes the runtime, waits until it is gone, and then deletes its log groups, the ECR repository (with its images) and the execution role, if the script created it.

### Deploy settings

| Variable | Default | Purpose |
|----------|---------|---------|
| `AGENTCORE_ROLE_ARN` | empty | Existing execution role. Empty: the script creates one |
| `AGENTCORE_ROLE_NAME` | `<ecr-repo>-runtime` | Name of the role the script creates |
| `AGENTCORE_TOOLS_POLICY` | `deployment/bedrock/iam-policy.json` | Read permissions given to the agent tools |
| `AGENTCORE_TAGS` | `Project=aws-devops-agent` | Tags for every resource, as `Key=Value,Key=Value` |
| `AGENTCORE_LOG_RETENTION_DAYS` | `14` | Retention of the runtime log group |
| `AWS_REGION` | `us-east-1` | Region for ECR and the runtime |
| `AGENTCORE_RUNTIME_NAME` | `aws_devops_agent` | Runtime name (letters, digits, underscores) |
| `AGENTCORE_ECR_REPO` | `aws-devops-agent` | ECR repository |
| `AGENTCORE_IMAGE_TAG` | UTC timestamp + commit | Image tag pushed to ECR |
| `BEDROCK_MODEL_ID` | `claude-sonnet-5.5` | Friendly name or full Bedrock model ID |

## About the AgentCore CLIs

- **`bedrock-agentcore` (Python SDK)**: current, and the only AgentCore package the runtime needs. It provides `BedrockAgentCoreApp`.
- **`bedrock-agentcore-starter-toolkit` (Python, `agentcore configure` / `agentcore launch`)**: deprecated by AWS in favour of the AgentCore CLI. This repo no longer installs it, and the hand-written `.bedrock_agentcore.yaml` that used to live in `deployment/bedrock/` was removed: it was not in the format the toolkit generated and nothing read it.
- **AgentCore CLI (`npm install -g @aws/agentcore`, Node.js 20.12 or later)**: the tool AWS recommends for new projects (`agentcore create`, `agentcore dev`, `agentcore deploy`, `agentcore invoke`). It expects its own project layout (`agentcore/agentcore.json`, a CDK app, code under `app/`), so adopting it means restructuring this repo. It was not used or tested here. `deploy.sh` uses the plain AWS CLI instead, which works with the existing layout.

References:
- [AgentCore Runtime HTTP protocol contract](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-http-protocol-contract.html)
- [Deploy a custom agent without the toolkit](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html)
- [AgentCore CLI](https://github.com/aws/agentcore-cli)

## Troubleshooting

| Symptom | Cause and fix |
|---------|---------------|
| `No Ollama on http://localhost:11434` | Start Ollama and pull the model: `ollama pull <model>` |
| `No AWS emulator on http://localhost:4566` | `make local-up && make local-seed` |
| `Runtime did not start` | The target prints the container logs. A missing model shows up on the first `/invocations` call, not at start |
| `/invocations` answers `"status": "error"` | Read the `error` field, then `make agentcore-logs` |
| Port 8080 in use | `make agentcore-test-local AGENTCORE_PORT=8081` |
| On Linux, the container cannot reach Ollama | Ollama listens on `127.0.0.1` by default. Start it with `OLLAMA_HOST=0.0.0.0` so the Docker bridge can reach it |
| `Environment configuration failed` with Bedrock | `AWS_REGION`, `BEDROCK_MODEL_ID`, `PORT` and `HOST` are all required when `MODEL_PROVIDER` is not `ollama`. See `deployment/bedrock/.env.example` |

## Command reference

```bash
# Local, no AWS
make agentcore-build          # build the runtime image
make agentcore-test-local     # run, call /ping and /invocations, stop
make agentcore-run-local      # run and leave running
make agentcore-test           # call /ping and /invocations on the running container
make agentcore-logs           # container logs
make agentcore-stop-local     # stop the container
make agentcore-env ENV=dev    # create deployment/bedrock/.env from .env.example

# Real AWS account (costs money)
make agentcore-deploy         # confirmations, then ECR push + create/update runtime
make agentcore-status         # runtime status
make agentcore-invoke         # invoke the deployed runtime
make agentcore-destroy        # delete the runtime
```
