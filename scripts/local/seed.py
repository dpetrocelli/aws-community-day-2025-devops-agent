#!/usr/bin/env python3
"""Seed the local AWS emulator with demo resources for the DevOps agent.

Creates a small, deliberately wasteful and insecure "account":
  - 1 running + 1 stopped EC2 instance
  - 2 unattached EBS volumes
  - 1 unassociated Elastic IP
  - 1 security group with SSH/RDP open to the world
  - 2 S3 buckets (one with a public-read bucket policy)
  - CloudWatch CPU datapoints and an alarm for the running instance
  - Security Hub enabled with two findings, one AWS Config rule, an Organization
  - a sample Cost Explorer bill by service (moto only; fixed figures, not metered usage)

Only talks to the endpoint in AWS_ENDPOINT_URL (default http://localhost:4566),
never to real AWS. Each step is independent: a failure is reported and the
script carries on, so it can be used against any emulator.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566")
REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
TAG = {"Key": "Project", "Value": "devops-agent-local-demo"}


def client(service: str):
    return boto3.client(
        service,
        endpoint_url=ENDPOINT,
        region_name=REGION,
        aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID", "test"),
        aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY", "test"),
        config=Config(retries={"max_attempts": 1}, connect_timeout=5, read_timeout=20),
    )


def _tags(resource_type: str, name: str) -> list[dict]:
    return [{"ResourceType": resource_type, "Tags": [TAG, {"Key": "Name", "Value": name}]}]


def seed_instances(state: dict) -> str:
    ec2 = client("ec2")
    images = ec2.describe_images(Owners=["amazon"]).get("Images", [])
    ami = images[0]["ImageId"] if images else "ami-12345678"
    running = ec2.run_instances(
        ImageId=ami, InstanceType="t3.micro", MinCount=1, MaxCount=1,
        TagSpecifications=_tags("instance", "web-prod-1"),
    )["Instances"][0]["InstanceId"]
    stopped = ec2.run_instances(
        ImageId=ami, InstanceType="m5.large", MinCount=1, MaxCount=1,
        TagSpecifications=_tags("instance", "batch-forgotten"),
    )["Instances"][0]["InstanceId"]
    ec2.stop_instances(InstanceIds=[stopped])
    state["running"] = running
    return f"running={running} (t3.micro) stopped={stopped} (m5.large)"


def seed_volumes(state: dict) -> str:
    ec2 = client("ec2")
    ids = [
        ec2.create_volume(
            AvailabilityZone=f"{REGION}a", Size=size, VolumeType=vtype,
            TagSpecifications=_tags("volume", name),
        )["VolumeId"]
        for size, vtype, name in ((100, "gp2", "old-data"), (50, "gp3", "orphan-backup"))
    ]
    return "unattached " + ", ".join(ids)


def seed_eip(state: dict) -> str:
    return "unassociated " + client("ec2").allocate_address(Domain="vpc")["PublicIp"]


def seed_security_group(state: dict) -> str:
    ec2 = client("ec2")
    vpcs = ec2.describe_vpcs().get("Vpcs", [])
    vpc_id = vpcs[0]["VpcId"] if vpcs else ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    sg = ec2.create_security_group(
        GroupName="wide-open-admin", Description="SSH and RDP open to the world", VpcId=vpc_id
    )["GroupId"]
    ec2.authorize_security_group_ingress(
        GroupId=sg,
        IpPermissions=[
            {"IpProtocol": "tcp", "FromPort": port, "ToPort": port, "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}
            for port in (22, 3389)
        ],
    )
    state["security_group"] = sg
    return f"{sg} with 22 and 3389 open to 0.0.0.0/0"


def seed_s3(state: dict) -> str:
    s3 = client("s3")
    s3.create_bucket(Bucket="devops-agent-demo-logs")
    s3.put_object(Bucket="devops-agent-demo-logs", Key="app/2025/app.log", Body=b"demo log line\n")
    public = "devops-agent-demo-public-assets"
    s3.create_bucket(Bucket=public)
    policy = {
        "Version": "2012-10-17",
        "Statement": [{"Sid": "PublicRead", "Effect": "Allow", "Principal": "*",
                       "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{public}/*"}],
    }
    s3.put_bucket_policy(Bucket=public, Policy=json.dumps(policy))
    return f"devops-agent-demo-logs, {public} (public-read bucket policy)"


def seed_cloudwatch(state: dict) -> str:
    cw = client("cloudwatch")
    instance_id = state.get("running", "i-00000000000000000")
    dims = [{"Name": "InstanceId", "Value": instance_id}]
    now = datetime.now(timezone.utc)
    cw.put_metric_data(
        Namespace="AWS/EC2",
        MetricData=[
            {"MetricName": "CPUUtilization", "Dimensions": dims, "Unit": "Percent",
             "Timestamp": now - timedelta(minutes=5 * i), "Value": 2.0 + (i % 3)}
            for i in range(12)
        ],
    )
    cw.put_metric_alarm(
        AlarmName="web-prod-1-low-cpu", Namespace="AWS/EC2", MetricName="CPUUtilization",
        Dimensions=dims, Statistic="Average", Period=300, EvaluationPeriods=1,
        Threshold=5.0, ComparisonOperator="LessThanThreshold",
    )
    return f"12 CPU datapoints (~3%) + alarm for {instance_id}"


def seed_security_hub(state: dict) -> str:
    hub = client("securityhub")
    try:
        hub.enable_security_hub()
    except ClientError as exc:
        if "ResourceConflict" not in str(exc):
            raise
    account = client("sts").get_caller_identity()["Account"]
    now = datetime.now(timezone.utc).isoformat()
    findings = [
        {
            "SchemaVersion": "2018-10-08",
            "Id": f"devops-agent-demo/{finding_id}",
            "ProductArn": f"arn:aws:securityhub:{REGION}:{account}:product/{account}/default",
            "GeneratorId": "devops-agent-local-demo",
            "AwsAccountId": account,
            "Types": ["Software and Configuration Checks/AWS Security Best Practices"],
            "CreatedAt": now,
            "UpdatedAt": now,
            "Severity": {"Label": severity},
            "Title": title,
            "Description": description,
            "Resources": [{"Type": resource_type, "Id": resource_id, "Region": REGION}],
            "Compliance": {"Status": "FAILED"},
            "Workflow": {"Status": "NEW"},
            "RecordState": "ACTIVE",
        }
        for finding_id, severity, title, description, resource_type, resource_id in (
            ("open-admin-ports", "HIGH", "Security group allows SSH and RDP from 0.0.0.0/0",
             "Security group wide-open-admin exposes ports 22 and 3389 to the internet.",
             "AwsEc2SecurityGroup", state.get("security_group", "wide-open-admin")),
            ("public-bucket", "CRITICAL", "S3 bucket allows public read access",
             "Bucket devops-agent-demo-public-assets has a bucket policy granting s3:GetObject to everyone.",
             "AwsS3Bucket", "arn:aws:s3:::devops-agent-demo-public-assets"),
        )
    ]
    result = hub.batch_import_findings(Findings=findings)
    return f"enabled, {result.get('SuccessCount', len(findings))} findings imported"


def seed_config_rule(state: dict) -> str:
    client("config").put_config_rule(
        ConfigRule={
            "ConfigRuleName": "s3-bucket-public-read-prohibited",
            "Source": {"Owner": "AWS", "SourceIdentifier": "S3_BUCKET_PUBLIC_READ_PROHIBITED"},
        }
    )
    return "rule s3-bucket-public-read-prohibited"


def seed_organization(state: dict) -> str:
    org = client("organizations")
    try:
        org_id = org.create_organization(FeatureSet="ALL")["Organization"]["Id"]
    except ClientError as exc:
        if "AlreadyInOrganization" not in str(exc):
            raise
        org_id = org.describe_organization()["Organization"]["Id"]
    return f"organization {org_id}"


DEMO_COSTS = (
    ("Amazon Elastic Compute Cloud - Compute", "412.80"),
    ("Amazon Relational Database Service", "236.15"),
    ("Amazon Simple Storage Service", "58.42"),
    ("EC2 - Other", "47.90"),
    ("AmazonCloudWatch", "21.33"),
    ("AWS Config", "6.05"),
)
COST_QUEUE_COPIES = 40


def demo_cost_result(start: str, end: str) -> dict:
    """One GetCostAndUsage answer: last month's bill grouped by service, plus the total."""
    total = f"{sum(float(amount) for _, amount in DEMO_COSTS):.2f}"

    def metrics(amount: str) -> dict:
        return {name: {"Amount": amount, "Unit": "USD"} for name in ("BlendedCost", "UnblendedCost")}

    return {
        "ResultsByTime": [{
            "TimePeriod": {"Start": start, "End": end},
            "Total": metrics(total),
            "Groups": [{"Keys": [service], "Metrics": metrics(amount)} for service, amount in DEMO_COSTS],
            "Estimated": False,
        }],
        "GroupDefinitions": [{"Type": "DIMENSION", "Key": "SERVICE"}],
    }


def seed_cost_explorer(state: dict) -> str:
    """Emulators do not meter usage, so Cost Explorer is empty unless answers are preloaded.

    moto keeps a queue of canned GetCostAndUsage answers: each distinct request takes the
    next one. The same sample bill is queued several times so every query the agent makes
    gets it. The figures are fixed sample data, whatever period or grouping is asked for.
    """
    end = datetime.now(timezone.utc).date()
    result = demo_cost_result((end - timedelta(days=30)).isoformat(), end.isoformat())
    request = urllib.request.Request(
        ENDPOINT.rstrip("/") + "/moto-api/static/ce/cost-and-usage-results",
        data=json.dumps({"results": [result] * COST_QUEUE_COPIES}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10):
            pass
    except (urllib.error.URLError, OSError) as exc:
        raise SeedSkipped("no Cost Explorer preload API on this emulator (moto only); costs will read as $0") from exc
    total = result["ResultsByTime"][0]["Total"]["BlendedCost"]["Amount"]
    return f"sample bill of ${total} across {len(DEMO_COSTS)} services (fixed sample data)"


class SeedSkipped(Exception):
    """The emulator has no way to hold this kind of data; not a failure of the seed."""


def reset_emulator() -> str:
    """Best-effort wipe so re-seeding does not pile up duplicates (moto and MiniStack)."""
    for path in ("/moto-api/reset", "/_ministack/reset"):
        try:
            request = urllib.request.Request(ENDPOINT.rstrip("/") + path, method="POST")
            with urllib.request.urlopen(request, timeout=10) as response:
                if response.status == 200:
                    return f"state reset via {path}"
        except (urllib.error.URLError, OSError):
            continue
    return "no reset endpoint (resources are added to the existing state)"


STEPS: list[tuple[str, Callable[[dict], str]]] = [
    ("EC2 instances", seed_instances),
    ("EBS volumes", seed_volumes),
    ("Elastic IP", seed_eip),
    ("Security group", seed_security_group),
    ("S3 buckets", seed_s3),
    ("CloudWatch", seed_cloudwatch),
    ("Security Hub", seed_security_hub),
    ("AWS Config", seed_config_rule),
    ("Organizations", seed_organization),
    ("Cost Explorer", seed_cost_explorer),
]


def main() -> int:
    host = ENDPOINT.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0]
    if host not in {"localhost", "127.0.0.1", "::1", "[::1]", "host.docker.internal"} and not os.environ.get(
        "SEED_ALLOW_REMOTE"
    ):
        print(f"Refusing to seed non-local endpoint {ENDPOINT} (set SEED_ALLOW_REMOTE=1 to override)")
        return 2

    print(f"Seeding emulator at {ENDPOINT} ({REGION})")
    try:
        client("sts").get_caller_identity()
    except (ClientError, BotoCoreError) as exc:
        print(f"Emulator not reachable: {str(exc)[:160]}\nStart it first with: make local-up")
        return 2
    if "--no-reset" not in sys.argv:
        print(f"  {reset_emulator()}")
    state: dict = {}
    failures = skipped = 0
    for name, step in STEPS:
        try:
            print(f"  OK    {name}: {step(state)}")
        except SeedSkipped as exc:
            skipped += 1
            print(f"  SKIP  {name}: {exc}")
        except (ClientError, BotoCoreError) as exc:
            failures += 1
            print(f"  FAIL  {name}: {str(exc)[:160]}")
    summary = f"Done: {len(STEPS) - failures - skipped}/{len(STEPS)} steps seeded"
    print(summary + (f", {skipped} skipped (not supported by this emulator)" if skipped else ""))
    return 1 if failures + skipped == len(STEPS) else 0


if __name__ == "__main__":
    sys.exit(main())
