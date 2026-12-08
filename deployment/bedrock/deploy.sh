#!/usr/bin/env bash
# Deploy the image to Amazon Bedrock AgentCore Runtime.
#
# NEEDS A REAL AWS ACCOUNT AND COSTS MONEY (ECR storage, AgentCore Runtime sessions,
# Bedrock model tokens, CloudWatch logs). Nothing here runs in local mode.
#
#   AGENTCORE_ROLE_ARN=arn:aws:iam::<account>:role/<runtime-role> ./deploy.sh deploy
#   ./deploy.sh status | invoke "prompt" | destroy
#
# Uses only the AWS CLI v2 (bedrock-agentcore-control / bedrock-agentcore) and Docker.
set -euo pipefail

if [ -n "${AWS_ENDPOINT_URL:-}" ]; then
  echo "AWS_ENDPOINT_URL is set (${AWS_ENDPOINT_URL}): this looks like local mode. Refusing to run." >&2
  exit 1
fi

REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
NAME="${AGENTCORE_RUNTIME_NAME:-aws_devops_agent}"      # [a-zA-Z][a-zA-Z0-9_]{0,47}
REPO="${AGENTCORE_ECR_REPO:-aws-devops-agent}"
TAG="${AGENTCORE_IMAGE_TAG:-latest}"
MODEL="${BEDROCK_MODEL_ID:-claude-sonnet-5.5}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CTL=(aws bedrock-agentcore-control --region "$REGION")

runtime_id() {
  "${CTL[@]}" list-agent-runtimes \
    --query "agentRuntimes[?agentRuntimeName=='${NAME}'].agentRuntimeId | [0]" --output text
}

case "${1:-}" in
  deploy)
    : "${AGENTCORE_ROLE_ARN:?Set AGENTCORE_ROLE_ARN to the IAM execution role of the runtime}"
    ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
    REGISTRY="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
    URI="${REGISTRY}/${REPO}:${TAG}"
    echo "Account ${ACCOUNT}, region ${REGION}, image ${URI}, runtime ${NAME}"

    aws ecr describe-repositories --region "$REGION" --repository-names "$REPO" >/dev/null 2>&1 \
      || aws ecr create-repository --region "$REGION" --repository-name "$REPO" >/dev/null
    aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
    # Bedrock-only image: no local-model client inside
    docker buildx build --platform linux/arm64 --build-arg EXTRA_PIP="" \
      -f "$ROOT/deployment/bedrock/Dockerfile" -t "$URI" --push "$ROOT"

    ARTIFACT="{\"containerConfiguration\":{\"containerUri\":\"${URI}\"}}"
    # JSON form because CROSS_ACCOUNT_ROLES contains commas. Optional agent settings
    # are passed to the runtime only when they are set in this shell.
    ENVVARS="$(REGION="$REGION" MODEL="$MODEL" python3 -c '
import json, os
env = {"AWS_REGION": os.environ["REGION"], "BEDROCK_MODEL_ID": os.environ["MODEL"], "PORT": "8080", "HOST": "0.0.0.0"}
for name in ("CROSS_ACCOUNT_ROLES", "CROSS_ACCOUNT_ROLE_NAME", "ALLOW_CROSS_ACCOUNT_WRITES", "GITHUB_DRY_RUN", "LOG_LEVEL"):
    if os.environ.get(name):
        env[name] = os.environ[name]
print(json.dumps(env))')"
    ID="$(runtime_id)"
    if [ -z "$ID" ] || [ "$ID" = "None" ]; then
      "${CTL[@]}" create-agent-runtime --agent-runtime-name "$NAME" \
        --agent-runtime-artifact "$ARTIFACT" --role-arn "$AGENTCORE_ROLE_ARN" \
        --network-configuration networkMode=PUBLIC --environment-variables "$ENVVARS" \
        --query '{arn:agentRuntimeArn,status:status}'
    else
      "${CTL[@]}" update-agent-runtime --agent-runtime-id "$ID" \
        --agent-runtime-artifact "$ARTIFACT" --role-arn "$AGENTCORE_ROLE_ARN" \
        --network-configuration networkMode=PUBLIC --environment-variables "$ENVVARS" \
        --query '{arn:agentRuntimeArn,status:status}'
    fi
    ;;
  status)
    ID="$(runtime_id)"
    if [ -z "$ID" ] || [ "$ID" = "None" ]; then echo "No runtime named ${NAME} in ${REGION}"; exit 0; fi
    "${CTL[@]}" get-agent-runtime --agent-runtime-id "$ID" \
      --query '{arn:agentRuntimeArn,status:status,version:agentRuntimeVersion,updated:lastUpdatedAt}'
    ;;
  invoke)
    ID="$(runtime_id)"
    if [ -z "$ID" ] || [ "$ID" = "None" ]; then echo "No runtime named ${NAME} in ${REGION}" >&2; exit 1; fi
    ARN="$("${CTL[@]}" get-agent-runtime --agent-runtime-id "$ID" --query agentRuntimeArn --output text)"
    OUT="$(mktemp)"
    PAYLOAD="$(python3 -c 'import json,sys; print(json.dumps({"prompt": sys.argv[1]}))' "${2:-What can you do?}")"
    # The session id must be at least 33 characters
    aws bedrock-agentcore invoke-agent-runtime --region "$REGION" --agent-runtime-arn "$ARN" \
      --runtime-session-id "session-$(uuidgen | tr 'A-Z' 'a-z')" \
      --content-type application/json --cli-binary-format raw-in-base64-out \
      --payload "$PAYLOAD" "$OUT" >/dev/null
    cat "$OUT"; echo; rm -f "$OUT"
    ;;
  destroy)
    ID="$(runtime_id)"
    if [ -z "$ID" ] || [ "$ID" = "None" ]; then echo "No runtime named ${NAME} in ${REGION}"; exit 0; fi
    "${CTL[@]}" delete-agent-runtime --agent-runtime-id "$ID" --query status
    echo "Runtime deleted. The ECR repository ${REPO} is kept; delete it with:"
    echo "  aws ecr delete-repository --region ${REGION} --repository-name ${REPO} --force"
    ;;
  *)
    echo "usage: $0 deploy|status|invoke [prompt]|destroy" >&2; exit 2 ;;
esac
