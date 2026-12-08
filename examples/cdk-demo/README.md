# CDK demo app

A deliberately bad CDK app (Python) for the agent to analyze. **Do not deploy it.**

Planted problems: an `m5.2xlarge` web server, a security group with SSH open to
`0.0.0.0/0`, an unencrypted single-AZ database without backups, two NAT gateways for a
tiny workload, and an S3 bucket with public access allowed.

## Files

| File | Purpose |
|---|---|
| `app.py`, `cdk.json`, `requirements.txt` | The CDK app |
| `cdk.out/DevOpsAgentDemoStack.template.json` | Synthesized CloudFormation template. When the CDK CLI is not installed, the agent analyzes this file instead of running `cdk synth` |

## Try it

From the repository root:

```bash
make example TYPE=cdk
```

Without an AWS account (local mode):

```bash
make local-demo LOCAL_QUERY="Generate a CDK optimization report for my project in examples/cdk-demo"
```

## Regenerate the template

With the CDK CLI (`npm install -g aws-cdk`):

```bash
cd examples/cdk-demo
pip install -r requirements.txt
cdk synth
```

Without the CLI (needs Node.js and uv):

```bash
cd examples/cdk-demo
CDK_OUTDIR=cdk.out uv run --no-project --with-requirements requirements.txt python app.py
```

Synthesis is offline: it does not call AWS.
