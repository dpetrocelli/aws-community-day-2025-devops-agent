#!/usr/bin/env python3
"""Demo CDK app for the AWS DevOps Agent.

Wasteful and insecure on purpose (oversized instance, SSH open to the world,
unencrypted bucket and database) so the agent has something to report.
DO NOT deploy it to a real account: it only needs to be synthesized.
"""

import aws_cdk as cdk
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from constructs import Construct


class DemoStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        vpc = ec2.Vpc(self, "Vpc", max_azs=2, nat_gateways=2)

        # Finding: SSH open to the internet
        web_sg = ec2.SecurityGroup(self, "WebSg", vpc=vpc, description="Web tier")
        web_sg.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(22), "SSH from anywhere")
        web_sg.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(80), "HTTP")

        # Finding: m5.2xlarge for a small web server
        ec2.Instance(
            self,
            "Web",
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            instance_type=ec2.InstanceType("m5.2xlarge"),
            machine_image=ec2.MachineImage.generic_linux({"us-east-1": "ami-12345678"}),
            security_group=web_sg,
        )

        # Finding: unencrypted, single-AZ database on a large instance class
        rds.DatabaseInstance(
            self,
            "Database",
            engine=rds.DatabaseInstanceEngine.mysql(version=rds.MysqlEngineVersion.VER_8_0),
            instance_type=ec2.InstanceType("m5.xlarge"),
            vpc=vpc,
            allocated_storage=200,
            storage_encrypted=False,
            multi_az=False,
            backup_retention=cdk.Duration.days(0),
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )

        # Finding: no encryption, no versioning, public access not blocked
        s3.Bucket(
            self,
            "Assets",
            encryption=s3.BucketEncryption.UNENCRYPTED,
            versioned=False,
            block_public_access=s3.BlockPublicAccess(
                block_public_acls=False,
                block_public_policy=False,
                ignore_public_acls=False,
                restrict_public_buckets=False,
            ),
        )


app = cdk.App()
DemoStack(app, "DevOpsAgentDemoStack", env=cdk.Environment(account="123456789012", region="us-east-1"))
app.synth()
