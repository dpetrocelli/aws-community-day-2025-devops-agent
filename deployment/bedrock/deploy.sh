#!/usr/bin/env bash
# Deploy the image to Amazon Bedrock AgentCore Runtime.
#
# NEEDS A REAL AWS ACCOUNT AND COSTS MONEY (ECR storage, AgentCore Runtime sessions,
# Bedrock model tokens, CloudWatch logs). Nothing here runs in local mode.
#
#   ./deploy.sh deploy                 # creates the execution role too, if none is given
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
ROLE_NAME="${AGENTCORE_ROLE_NAME:-${REPO}-runtime}"     # used only when AGENTCORE_ROLE_ARN is not set
MODEL="${BEDROCK_MODEL_ID:-claude-sonnet-5.5}"
LOG_RETENTION_DAYS="${AGENTCORE_LOG_RETENTION_DAYS:-14}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/deployment/bedrock"
TOOLS_POLICY="${AGENTCORE_TOOLS_POLICY:-$HERE/iam-policy.json}"
# Unique tag per build, so a runtime version always points at the image it was created with
TAG="${AGENTCORE_IMAGE_TAG:-$(date -u +%Y%m%d%H%M%S)-$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo nogit)}"
# Tags for every resource the script creates: "Key=Value,Key=Value"
TAGS="${AGENTCORE_TAGS:-Project=aws-devops-agent}"
MARK_KEY="CreatedBy"; MARK_VALUE="aws-devops-agent-deploy"   # marks the role as ours to delete
CTL=(aws bedrock-agentcore-control --region "$REGION")

# "A=1,B=2" -> "Key=A,Value=1 Key=B,Value=2" (the form ECR and IAM take)
kv_tags() { echo "$1" | tr ',' '\n' | sed -E 's/^([^=]+)=(.*)$/Key=\1,Value=\2/' | tr '\n' ' '; }

runtime_id() {
  "${CTL[@]}" list-agent-runtimes \
    --query "agentRuntimes[?agentRuntimeName=='${NAME}'].agentRuntimeId | [0]" --output text
}

# Execution role: trust limited to AgentCore in this account, the minimum the runtime
# needs to start (runtime-role-policy.json) and the read permissions of the agent tools.
ensure_role() {
  local account="$1" tmp mark
  if aws iam get-role --role-name "$ROLE_NAME" >/dev/null 2>&1; then
    mark="$(aws iam list-role-tags --role-name "$ROLE_NAME" \
      --query "Tags[?Key=='${MARK_KEY}'].Value | [0]" --output text)"
    if [ "$mark" != "$MARK_VALUE" ]; then
      # Not created by this script: use it as it is, do not touch its policies
      echo "Using existing role ${ROLE_NAME} unchanged" >&2
      echo "arn:aws:iam::${account}:role/${ROLE_NAME}"; return
    fi
  else
    echo "Creating execution role ${ROLE_NAME}" >&2
    # shellcheck disable=SC2046
    aws iam create-role --role-name "$ROLE_NAME" \
      --description "AgentCore Runtime execution role for ${NAME}" \
      --assume-role-policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"bedrock-agentcore.amazonaws.com\"},\"Action\":\"sts:AssumeRole\",\"Condition\":{\"StringEquals\":{\"aws:SourceAccount\":\"${account}\"},\"ArnLike\":{\"aws:SourceArn\":\"arn:aws:bedrock-agentcore:${REGION}:${account}:*\"}}}]}" \
      --tags $(kv_tags "$TAGS") "Key=${MARK_KEY},Value=${MARK_VALUE}" >/dev/null
  fi
  tmp="$(mktemp)"
  sed -e "s/__ACCOUNT__/${account}/g" -e "s/__REGION__/${REGION}/g" -e "s/__REPO__/${REPO}/g" \
    "$HERE/runtime-role-policy.json" > "$tmp"
  aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name runtime --policy-document "file://$tmp"
  rm -f "$tmp"
  aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name agent-tools --policy-document "file://$TOOLS_POLICY"
  echo "arn:aws:iam::${account}:role/${ROLE_NAME}"
}

case "${1:-}" in
  deploy)
    ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
    REGISTRY="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
    URI="${REGISTRY}/${REPO}:${TAG}"
    echo "Account ${ACCOUNT}, region ${REGION}, image ${URI}, runtime ${NAME}"

    ROLE_ARN="${AGENTCORE_ROLE_ARN:-}"
    [ -n "$ROLE_ARN" ] || ROLE_ARN="$(ensure_role "$ACCOUNT")"
    echo "Execution role ${ROLE_ARN}"

    # shellcheck disable=SC2046
    aws ecr describe-repositories --region "$REGION" --repository-names "$REPO" >/dev/null 2>&1 \
      || aws ecr create-repository --region "$REGION" --repository-name "$REPO" \
           --tags $(kv_tags "$TAGS") >/dev/null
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
      # A role created a moment ago is not visible to AgentCore yet: retry while it propagates
      for attempt in 1 2 3 4 5 6; do
        if "${CTL[@]}" create-agent-runtime --agent-runtime-name "$NAME" \
          --agent-runtime-artifact "$ARTIFACT" --role-arn "$ROLE_ARN" \
          --network-configuration networkMode=PUBLIC --protocol-configuration serverProtocol=HTTP \
          --environment-variables "$ENVVARS" --tags "$TAGS" \
          --query '{arn:agentRuntimeArn,status:status}'; then break; fi
        [ "$attempt" -lt 6 ] || { echo "create-agent-runtime failed" >&2; exit 1; }
        echo "Retrying in 10 s (attempt ${attempt})..." >&2; sleep 10
      done
      ID="$(runtime_id)"
    else
      "${CTL[@]}" update-agent-runtime --agent-runtime-id "$ID" \
        --agent-runtime-artifact "$ARTIFACT" --role-arn "$ROLE_ARN" \
        --network-configuration networkMode=PUBLIC --protocol-configuration serverProtocol=HTTP \
        --environment-variables "$ENVVARS" \
        --query '{arn:agentRuntimeArn,status:status}'
    fi

    # Log group of the default endpoint: created here so it is tagged and its logs expire
    LOG_GROUP="/aws/bedrock-agentcore/runtimes/${ID}-DEFAULT"
    aws logs create-log-group --region "$REGION" --log-group-name "$LOG_GROUP" --tags "$TAGS" 2>/dev/null || true
    aws logs put-retention-policy --region "$REGION" --log-group-name "$LOG_GROUP" \
      --retention-in-days "$LOG_RETENTION_DAYS"
    echo "Logs: ${LOG_GROUP} (kept ${LOG_RETENTION_DAYS} days)"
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
    # Deletes everything deploy created: runtime, log groups, ECR repository and,
    # when this script created it, the execution role.
    ID="$(runtime_id)"
    if [ -z "$ID" ] || [ "$ID" = "None" ]; then
      echo "No runtime named ${NAME} in ${REGION}"
    else
      "${CTL[@]}" delete-agent-runtime --agent-runtime-id "$ID" --query status
      echo "Waiting for the runtime to be deleted..."
      for _ in $(seq 1 60); do
        LEFT="$(runtime_id)"
        if [ -z "$LEFT" ] || [ "$LEFT" = "None" ]; then break; fi
        sleep 10
      done
      LEFT="$(runtime_id)"
      if [ -n "$LEFT" ] && [ "$LEFT" != "None" ]; then
        echo "Runtime ${ID} is still being deleted; run destroy again later for the rest." >&2; exit 1
      fi
      for LG in $(aws logs describe-log-groups --region "$REGION" \
          --log-group-name-prefix "/aws/bedrock-agentcore/runtimes/${ID}-" \
          --query 'logGroups[].logGroupName' --output text); do
        aws logs delete-log-group --region "$REGION" --log-group-name "$LG" && echo "Deleted log group ${LG}"
      done
    fi
    if aws ecr describe-repositories --region "$REGION" --repository-names "$REPO" >/dev/null 2>&1; then
      aws ecr delete-repository --region "$REGION" --repository-name "$REPO" --force >/dev/null
      echo "Deleted ECR repository ${REPO}"
    fi
    MARK="$(aws iam list-role-tags --role-name "$ROLE_NAME" \
      --query "Tags[?Key=='${MARK_KEY}'].Value | [0]" --output text 2>/dev/null || true)"
    if [ "$MARK" = "$MARK_VALUE" ]; then
      for POLICY in $(aws iam list-role-policies --role-name "$ROLE_NAME" --query PolicyNames --output text); do
        aws iam delete-role-policy --role-name "$ROLE_NAME" --policy-name "$POLICY"
      done
      aws iam delete-role --role-name "$ROLE_NAME" && echo "Deleted role ${ROLE_NAME}"
    fi
    ;;
  *)
    echo "usage: $0 deploy|status|invoke [prompt]|destroy" >&2; exit 2 ;;
esac
