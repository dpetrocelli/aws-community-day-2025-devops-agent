"""Offline tests for the bugs found while running local mode end to end (emulator + Ollama)."""

import boto3
import pytest
from botocore.stub import Stubber

from aws_devops_agent.config.aws_account_manager import AWSAccountManager
from aws_devops_agent.tools.aws_cost import resources


@pytest.fixture
def fake_credentials(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")


def _stub_client(monkeypatch, module, service):
    client = boto3.client(service, region_name="us-east-1")
    monkeypatch.setattr(module.boto3, "client", lambda *args, **kwargs: client)
    return client


# ---------------------------------------------------------------- unused resources
@pytest.mark.parametrize(
    "given, expected, unknown",
    [
        (None, resources.UNUSED_RESOURCE_TYPES, []),
        ([], resources.UNUSED_RESOURCE_TYPES, []),
        # What a small local model actually sent for "volumes, Elastic IPs and stopped EC2"
        (["EBS", "EIP", "EC2"], ["EBS", "EIP", "EC2_Stopped"], []),
        (["ebs_volumes", "Elastic IPs", "stopped-instances"], ["EBS", "EIP", "EC2_Stopped"], []),
        ("EBS, ElasticIP", ["EBS", "EIP"], []),
        (["all"], resources.UNUSED_RESOURCE_TYPES, []),
        (["EBS", "NAT"], ["EBS"], ["NAT"]),
        # Nothing recognisable must not become a silent "nothing unused"
        (["bogus"], resources.UNUSED_RESOURCE_TYPES, ["bogus"]),
    ],
)
def test_unused_resource_type_names_are_normalized(given, expected, unknown):
    assert resources._normalize_unused_resource_types(given) == (expected, unknown)


def test_unassociated_eip_with_empty_association_fields_is_reported(monkeypatch, fake_credentials):
    """moto returns InstanceId/NetworkInterfaceId as empty strings on a free address."""
    ec2 = _stub_client(monkeypatch, resources, "ec2")
    with Stubber(ec2) as stubber:
        stubber.add_response("describe_addresses", {"Addresses": [
            {"AllocationId": "eipalloc-free", "PublicIp": "198.51.100.1", "Domain": "vpc",
             "InstanceId": "", "NetworkInterfaceId": ""},
            {"AllocationId": "eipalloc-real-aws-free", "PublicIp": "198.51.100.2", "Domain": "vpc"},
            {"AllocationId": "eipalloc-used", "PublicIp": "198.51.100.3", "Domain": "vpc",
             "InstanceId": "i-0123456789abcdef0", "AssociationId": "eipassoc-1"},
            {"AllocationId": "eipalloc-eni", "PublicIp": "198.51.100.4", "Domain": "vpc",
             "NetworkInterfaceId": "eni-1", "AssociationId": "eipassoc-2"},
        ]})
        unused = resources._find_unused_elastic_ips("us-east-1")
    assert [eip["allocation_id"] for eip in unused] == ["eipalloc-free", "eipalloc-real-aws-free"]


def test_get_unused_resources_accepts_model_style_type_names(monkeypatch):
    monkeypatch.setattr(resources, "_find_unused_ebs_volumes", lambda region: [{"volume_id": "vol-1", "estimated_monthly_cost": 10.0}])
    monkeypatch.setattr(resources, "_find_unused_elastic_ips", lambda region: [{"allocation_id": "eipalloc-1"}])
    monkeypatch.setattr(resources, "_find_old_stopped_instances", lambda region, days: [{"instance_id": "i-1", "storage_cost": 8.0}])
    monkeypatch.setattr(resources, "_find_old_rds_snapshots", lambda region, days: pytest.fail("RDS was not requested"))

    result = resources.get_unused_resources(regions=["us-east-1"], resource_types=["EBS", "ElasticIP", "EC2", "NAT"])

    analysis = result["unused_analysis"]
    assert result["status"] == "success"
    assert analysis["resource_types_checked"] == ["EBS", "EIP", "EC2_Stopped"]
    assert analysis["ignored_resource_types"] == ["NAT"]
    assert analysis["total_unused_resources"] == 3
    assert analysis["total_monthly_waste"] == 21.65
    assert set(analysis["unused_by_category"]["us-east-1"]) == {"unused_ebs_volumes", "unused_elastic_ips", "stopped_instances"}


# ---------------------------------------------------------------- account detection
def test_account_manager_falls_back_to_env_credentials_without_a_profile(fake_credentials):
    """With AWS_CONFIG_FILE=/dev/null there is no "default" profile; env credentials must still work."""
    session = AWSAccountManager(region="us-east-1", profile="default")._new_session("us-east-1")
    assert session.region_name == "us-east-1"
    assert session.get_credentials().access_key == "test"


# ---------------------------------------------------------------- security tools
def test_security_posture_pages_findings_within_the_api_limit(monkeypatch, fake_credentials):
    """GetFindings rejects MaxResults above 100; the tool used to ask for 1000."""
    from aws_devops_agent.tools.aws_security import security_hub_analysis

    hub = _stub_client(monkeypatch, security_hub_analysis, "securityhub")
    expected = {"Filters": {"RecordState": [{"Value": "ACTIVE", "Comparison": "EQUALS"}]}, "MaxResults": 100}
    with Stubber(hub) as stubber:
        stubber.add_response("get_findings", {"Findings": []}, expected)
        result = security_hub_analysis.analyze_security_posture()
        stubber.assert_no_pending_responses()
    assert result["status"] == "success"
    assert result["total_findings"] == 0


def test_config_rules_are_still_listed_when_evaluations_cannot_be_read(monkeypatch, fake_credentials):
    """moto has no GetComplianceDetailsByConfigRule: the rules must still reach the model."""
    from aws_devops_agent.tools.aws_security import config_compliance

    config = _stub_client(monkeypatch, config_compliance, "config")
    with Stubber(config) as stubber:
        stubber.add_response("describe_config_rules", {"ConfigRules": [
            {"ConfigRuleName": "s3-bucket-public-read-prohibited",
             "Source": {"Owner": "AWS", "SourceIdentifier": "S3_BUCKET_PUBLIC_READ_PROHIBITED"}}]})
        stubber.add_client_error(
            "get_compliance_details_by_config_rule", service_error_code="500",
            service_message="<!doctype html>\n<html><title>500 Internal Server Error</title></html>",
        )
        result = config_compliance.analyze_config_compliance()
    assert result["status"] == "partial"
    assert result["rules_checked"] == ["s3-bucket-public-read-prohibited"]
    assert result["total_evaluations"] == 0
    assert "unknown" in result["message"]
    assert "\n" not in result["rule_errors"]["s3-bucket-public-read-prohibited"]


def test_trusted_advisor_lists_checks_when_results_are_unavailable(monkeypatch, fake_credentials):
    from aws_devops_agent.tools.aws_security import trusted_advisor

    support = _stub_client(monkeypatch, trusted_advisor, "support")
    check = {"id": "check-1", "name": "Security Groups - Unrestricted Access", "description": "d",
             "category": "security", "metadata": []}
    with Stubber(support) as stubber:
        stubber.add_response("describe_trusted_advisor_checks", {"checks": [check]}, {"language": "en"})
        stubber.add_client_error("describe_trusted_advisor_check_result", service_error_code="500")
        result = trusted_advisor.get_trusted_advisor_checks()
    assert result["status"] == "success"
    assert result["total_checks"] == 1
    assert result["check_results_unavailable"]
    assert result["analysis"]["category_breakdown"] == {"security": 1}


def test_wasted_spend_uses_live_volumes_and_invents_nothing(monkeypatch):
    """It used to crash on an undefined name, and its fallback figures were hardcoded samples."""
    from aws_devops_agent.tools.aws_cost import optimization

    monkeypatch.setattr(optimization, "get_underutilized_resources", lambda *args, **kwargs: {"status": "error"})
    monkeypatch.setattr(
        resources, "_find_unused_ebs_volumes",
        lambda region: [{"volume_id": "vol-1", "estimated_monthly_cost": 10.0}, {"volume_id": "vol-2", "estimated_monthly_cost": 4.0}],
    )
    result = optimization.calculate_wasted_spend()
    assert result["status"] == "success", result
    assert result["total_monthly_waste"] == 14.0
    assert result["waste_analysis"]["unattached_volumes"]["volume_ids"] == ["vol-1", "vol-2"]
    assert result["categories_not_measured"] == ["overprovisioned", "unused_services"]
    assert set(result["waste_analysis"]) == {"unattached_volumes"}
    assert result["priority_actions"] == ["unattached_volumes"]


# ---------------------------------------------------------------- inventory
def test_inventory_lists_real_resources_and_survives_unsupported_services(monkeypatch):
    def unsupported(region):
        raise RuntimeError("An error occurred (500)\n<!doctype html><html>not implemented</html>")

    collectors = {
        "EC2": lambda region: [{"instance_id": "i-1", "state": "running"}, {"instance_id": "i-2", "state": "stopped"}],
        "RDS": unsupported,
    }
    monkeypatch.setattr(resources, "_INVENTORY_COLLECTORS", collectors)
    monkeypatch.setattr(resources, "_inventory_s3_buckets", lambda: [{"bucket_name": "b"}])

    result = resources.scan_live_aws_resources(regions=["us-east-1"], resource_types=["instances", "S3 buckets", "rds"])

    inventory = result["inventory"]
    assert result["status"] == "success"
    assert inventory["resource_types_scanned"] == ["EC2", "S3", "RDS"]
    assert inventory["total_resources"] == 3
    assert inventory["regional_breakdown"]["us-east-1"]["counts"] == {"EC2": 2}
    assert inventory["global_resources"]["S3"]["count"] == 1
    assert inventory["scan_errors"] == {"us-east-1/RDS": "An error occurred (500)"}


def test_inventory_reports_ports_open_to_the_internet(monkeypatch, fake_credentials):
    ec2 = _stub_client(monkeypatch, resources, "ec2")
    world = [{"CidrIp": "0.0.0.0/0"}]
    with Stubber(ec2) as stubber:
        stubber.add_response("describe_security_groups", {"SecurityGroups": [
            {"GroupId": "sg-open", "GroupName": "wide-open-admin", "VpcId": "vpc-1", "IpPermissions": [
                {"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, "IpRanges": world},
                {"IpProtocol": "tcp", "FromPort": 3389, "ToPort": 3389, "IpRanges": world},
                {"IpProtocol": "tcp", "FromPort": 5432, "ToPort": 5432, "IpRanges": [{"CidrIp": "10.0.0.0/16"}]}]},
            {"GroupId": "sg-closed", "GroupName": "default", "VpcId": "vpc-1", "IpPermissions": []},
        ]})
        groups = resources._inventory_security_groups("us-east-1")
    assert groups[0]["inbound_ports_open_to_internet"] == ["22", "3389"]
    assert groups[1]["inbound_ports_open_to_internet"] == []


def test_inventory_tool_is_registered_with_the_agent():
    """Without it the model has no way to list instances or buckets and reaches for unrelated tools."""
    from pathlib import Path

    import aws_devops_agent.main as agent_main

    source = Path(agent_main.__file__).read_text()
    tool_list = source[source.index("all_tools = ["):source.index("self.tools_count")]
    assert "scan_live_aws_resources," in tool_list
    assert callable(agent_main.scan_live_aws_resources)


# ---------------------------------------------------------------- utilization
def test_ec2_utilization_buckets_come_from_cloudwatch_not_samples(monkeypatch, fake_credentials):
    monkeypatch.setattr(resources, "_get_ec2_utilization_metrics", lambda cloudwatch, ids, days: {
        "status": "success",
        "utilization_data": {
            "i-idle": {"avg_cpu_utilization": 3.0, "max_cpu_utilization": 4.0},
            "i-busy": {"avg_cpu_utilization": 55.0, "max_cpu_utilization": 80.0},
            "i-hot": {"avg_cpu_utilization": 97.0, "max_cpu_utilization": 100.0},
            "i-silent": {"error": "no datapoints"},
        },
    })
    result = resources.calculate_resource_utilization(resource_type="EC2")
    analysis = result["utilization_analysis"]
    buckets = {name: [item["instance_id"] for item in items] for name, items in analysis["utilization_distribution"].items()}
    assert buckets == {"underutilized": ["i-idle"], "well_utilized": ["i-busy"], "overutilized": ["i-hot"]}
    assert analysis["instances_without_metrics"] == ["i-silent"]
    assert analysis["total_resources_analyzed"] == 3
    assert analysis["potential_monthly_savings"] == 0.0
    assert "i-123" not in str(result)


@pytest.mark.parametrize("resource_type", ["RDS", "EBS"])
def test_unimplemented_utilization_types_are_errors_not_sample_data(resource_type):
    result = resources.calculate_resource_utilization(resource_type=resource_type)
    assert result["status"] == "error"
    assert "not implemented" in result["error"]


# ---------------------------------------------------------------- seed script
@pytest.fixture(scope="module")
def seed():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts" / "local" / "seed.py"
    spec = importlib.util.spec_from_file_location("local_seed", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_seed_cost_result_matches_what_the_cost_tools_parse(seed):
    result = seed.demo_cost_result("2025-01-01", "2025-01-31")
    period = result["ResultsByTime"][0]
    groups_total = sum(float(group["Metrics"]["BlendedCost"]["Amount"]) for group in period["Groups"])
    assert period["TimePeriod"] == {"Start": "2025-01-01", "End": "2025-01-31"}
    assert float(period["Total"]["BlendedCost"]["Amount"]) == pytest.approx(groups_total)
    assert all(set(group["Metrics"]) == {"BlendedCost", "UnblendedCost"} for group in period["Groups"])


def test_seed_cost_explorer_is_skipped_when_the_emulator_has_no_preload_api(seed, monkeypatch):
    import urllib.error

    def refuse(*args, **kwargs):
        raise urllib.error.URLError("not found")

    monkeypatch.setattr(seed.urllib.request, "urlopen", refuse)
    with pytest.raises(seed.SeedSkipped):
        seed.seed_cost_explorer({})
