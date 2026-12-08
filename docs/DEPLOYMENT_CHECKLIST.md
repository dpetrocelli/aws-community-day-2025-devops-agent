# 🚀 Production Deployment Checklist - Bedrock AgentCore

Use this list for every deployment of the agent to Amazon Bedrock AgentCore Runtime.
The commands and their details are in
[AGENTCORE_DEPLOYMENT_GUIDE.md](AGENTCORE_DEPLOYMENT_GUIDE.md).

Steps marked **(no AWS)** run on your machine and cost nothing. Steps marked
**(real AWS)** create billable resources: ECR storage, AgentCore Runtime sessions,
Bedrock model tokens and CloudWatch logs.

## 1. Before you start

### Code
- [ ] Offline tests pass: `make test`
- [ ] The CI workflow is green on the commit you are deploying
- [ ] Changes reviewed and approved

### Tools on the machine that deploys
- [ ] Docker with `buildx` (the image is built for `linux/arm64`)
- [ ] AWS CLI v2 with the `bedrock-agentcore-control` commands (`aws bedrock-agentcore-control help`)
- [ ] `aws sts get-caller-identity` shows the account you intend to deploy to

### AWS account
- [ ] Access to the Bedrock model in `BEDROCK_MODEL_ID`, in the target region
- [ ] IAM **execution role**: created by `deploy.sh`, or your own in `AGENTCORE_ROLE_ARN`, trusted by `bedrock-agentcore.amazonaws.com` and with the permissions in `runtime-role-policy.json`
- [ ] The role can pull from ECR, write CloudWatch logs and invoke the model
- [ ] The role has the read permissions from `deployment/bedrock/iam-policy.json`, minus the services you do not use
- [ ] The role has **no write permissions** beyond logs (the agent only reads from AWS)

### Agent settings
- [ ] `BEDROCK_MODEL_ID` and `AWS_REGION` chosen for production
- [ ] `LOG_LEVEL` is `INFO` or `WARNING`, not `DEBUG`
- [ ] Multi-account: `CROSS_ACCOUNT_ROLES` (or `CROSS_ACCOUNT_ROLE_NAME`) set, the `CrossAccountReadRole` statement of the policy points at that role name, and each target role is read-only and trusts the execution role
- [ ] `ALLOW_CROSS_ACCOUNT_WRITES` is **unset** unless tagging through the agent was explicitly approved
- [ ] GitHub: decided between no token (pull requests are described, never created), `GITHUB_DRY_RUN=true`, or a token scoped to the repositories the agent may touch
- [ ] No secret is written in the repository, the image or the deploy command history

## 2. Local verification (no AWS)

```bash
make agentcore-build
make agentcore-test-local
```

- [ ] The image builds
- [ ] `GET /ping` answers `{"status":"Healthy"}`
- [ ] `POST /invocations` returns `"status": "success"` with a sensible answer
- [ ] `make agentcore-logs` (with `KEEP=1` on the test) shows no startup errors

## 3. Deploy (real AWS)

```bash
export AWS_REGION=us-east-1
# optional: export AGENTCORE_ROLE_ARN=arn:aws:iam::<account-id>:role/<your-role>  (default: deploy.sh creates the role)
# optional: BEDROCK_MODEL_ID, CROSS_ACCOUNT_ROLES, CROSS_ACCOUNT_ROLE_NAME, GITHUB_DRY_RUN, LOG_LEVEL
make agentcore-deploy
```

- [ ] The confirmation prompt shows the expected **account**, **region** and **role**
- [ ] The person deploying is authorized for that account
- [ ] The image was pushed to ECR and the runtime was created or updated without errors

## 4. After the deployment (real AWS)

```bash
make agentcore-status
make agentcore-invoke AGENTCORE_PROMPT="What can you do?"
```

### First minutes
- [ ] `make agentcore-status` reports `READY`
- [ ] `make agentcore-invoke` returns an answer
- [ ] The runtime log group in CloudWatch Logs shows no errors

### Functional checks
Run each with `make agentcore-invoke AGENTCORE_PROMPT="..."`:
- [ ] Costs: "Analyze my AWS costs for the last 30 days" returns figures that match Cost Explorer
- [ ] Unused resources: "List unused resources in us-east-1" returns real resource IDs
- [ ] Security: "Review the security findings in this account"
- [ ] Compliance: "Check my AWS infrastructure for SOC2 compliance"
- [ ] Multi-account (if configured): "List EC2 instances in all my accounts" covers every configured account, and unreachable accounts appear as errors
- [ ] Pull requests: a request for one comes back as a dry run unless a token was deliberately configured

### Ongoing
- [ ] CloudWatch alarm on runtime errors
- [ ] AWS Budget or cost anomaly alert covering Bedrock and AgentCore
- [ ] A date to review the logs and the cost of the first week

## 5. Rollback

`make agentcore-deploy` updates the runtime in place. There is no automatic return to
the previous version.

**Go back to a previous image**
```bash
git checkout <last-good-commit>
make agentcore-deploy
```
- [ ] `make agentcore-status` reports `READY`
- [ ] `make agentcore-invoke` answers again

**Take the agent offline**
```bash
make agentcore-destroy     # same as make agentcore-rollback: deletes the runtime, its logs, the ECR repository and the role the script created
```
- [ ] The runtime is gone (`make agentcore-status`)
- [ ] The ECR repository is kept; delete it separately if it is no longer needed

**Afterwards**
- [ ] Root cause found in the CloudWatch logs
- [ ] Fix verified with `make agentcore-test-local` before deploying again

## 6. Security review

- [ ] Only authorized people hold the credentials that can run `make agentcore-deploy`
- [ ] The execution role follows least privilege (see section 1)
- [ ] Cross-account roles are read-only
- [ ] Prompts and answers in the logs contain no secrets
- [ ] Whoever calls the runtime is responsible for consent to write actions: behind the API there is no interactive confirmation (see [SAFETY_GUIDELINES.md](SAFETY_GUIDELINES.md))

## Contacts

| Role | Name | Contact |
|---|---|---|
| Deployment lead | | |
| AWS account owner | | |
| On call | | |

## Quick reference

```bash
# No AWS
make test
make agentcore-build
make agentcore-test-local        # KEEP=1 leaves the local runtime running
make agentcore-test              # call the local runtime
make agentcore-logs              # logs of the local runtime
make agentcore-monitor           # local runtime: state, /ping, recent logs
make agentcore-stop-local

# Real AWS (costs money)
make agentcore-deploy            # confirmation, ECR push, create or update the runtime
make agentcore-status
make agentcore-invoke AGENTCORE_PROMPT="..."
make agentcore-destroy           # delete everything deploy created (alias: agentcore-rollback)
```
