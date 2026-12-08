"""Offline tests for model/provider selection, the MCP client helpers and AWS Config."""

import sys
import types

import boto3
import pytest
from botocore.stub import Stubber

from aws_devops_agent.config.env_config import ConfigManager, EnvironmentConfig, get_config
from aws_devops_agent.mcp_clients import mcp_client as mcp_module
from aws_devops_agent.tools.aws_security import config_compliance


# ---------------------------------------------------------------- models / provider
def test_default_model_is_an_active_bedrock_profile(monkeypatch):
    monkeypatch.delenv("STRANDS_MODEL", raising=False)
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    config = get_config()
    assert config.model_provider == "bedrock"
    assert config.model.model_id == ConfigManager.AVAILABLE_MODELS[ConfigManager.DEFAULT_MODEL].model_id


@pytest.mark.parametrize("retired", ["3-5-sonnet-20241022", "claude-sonnet-4-20250514", "claude-3-haiku", "claude-3-sonnet"])
def test_no_retired_model_ids_in_table(retired):
    assert all(retired not in model.model_id for model in ConfigManager.AVAILABLE_MODELS.values())


def test_deprecated_aliases_resolve_to_available_models():
    for old_name, new_name in ConfigManager.DEPRECATED_ALIASES.items():
        assert ConfigManager.resolve_model(old_name) is ConfigManager.AVAILABLE_MODELS[new_name]


def test_raw_model_id_is_passed_through():
    assert ConfigManager.resolve_model("eu.amazon.nova-lite-v1:0").model_id == "eu.amazon.nova-lite-v1:0"
    env = EnvironmentConfig(aws_region="us-east-1", bedrock_model_id="eu.amazon.nova-lite-v1:0", port=8080, host="0.0.0.0")
    assert env.get_model_id() == "eu.amazon.nova-lite-v1:0"


def test_ollama_provider_from_environment(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "some-local-model:latest")
    monkeypatch.setenv("OLLAMA_HOST", "http://localhost:11434")
    config = get_config()
    assert config.model_provider == "ollama"
    assert config.model.model_id == "some-local-model:latest"
    assert config.ollama_host == "http://localhost:11434"


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "not-a-provider")
    with pytest.raises(ValueError, match="MODEL_PROVIDER"):
        get_config()


def test_build_model_uses_ollama_when_selected(monkeypatch):
    from aws_devops_agent.main import AWSDevOpsAgentV2

    captured = {}

    class FakeOllamaModel:
        def __init__(self, host, **model_config):
            captured.update(host=host, **model_config)

    fake_module = types.ModuleType("strands.models.ollama")
    fake_module.OllamaModel = FakeOllamaModel
    monkeypatch.setitem(sys.modules, "strands.models.ollama", fake_module)
    monkeypatch.setenv("MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "some-local-model:latest")

    agent = AWSDevOpsAgentV2.__new__(AWSDevOpsAgentV2)
    agent.config = get_config()
    assert isinstance(agent._build_model(), FakeOllamaModel)
    assert captured["model_id"] == "some-local-model:latest"

    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    agent.config = get_config()
    assert agent._build_model() == agent.config.model.model_id


# ---------------------------------------------------------------- MCP client helpers
def test_startup_timeout_is_configurable(monkeypatch):
    monkeypatch.delenv("MCP_STARTUP_TIMEOUT", raising=False)
    assert mcp_module.get_startup_timeout() == mcp_module.DEFAULT_STARTUP_TIMEOUT
    monkeypatch.setenv("MCP_STARTUP_TIMEOUT", "120")
    assert mcp_module.get_startup_timeout() == 120
    monkeypatch.setenv("MCP_STARTUP_TIMEOUT", "not-a-number")
    assert mcp_module.get_startup_timeout() == mcp_module.DEFAULT_STARTUP_TIMEOUT


def test_server_env_forwards_credentials_and_endpoint(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_ENDPOINT_URL", "http://localhost:5000")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    env = mcp_module.build_server_env("eu-west-1")
    assert env["AWS_REGION"] == "eu-west-1"
    assert env["AWS_ACCESS_KEY_ID"] == "test"
    assert env["AWS_ENDPOINT_URL"] == "http://localhost:5000"
    assert "AWS_PROFILE" not in env


def test_retired_mcp_packages_are_not_defaults():
    packages = [package for _, package in mcp_module.DEFAULT_SERVERS.values()]
    assert not any("awslabs.cost-explorer-mcp-server" in package for package in packages)
    assert not any("awslabs.terraform-mcp-server" in package for package in packages)


def test_parse_tool_result_shapes():
    ok = mcp_module.parse_tool_result({"status": "success", "content": [{"text": '{"ResultsByTime": []}'}]})
    assert ok == {"status": "success", "data": {"ResultsByTime": []}}
    failed = mcp_module.parse_tool_result({"status": "error", "content": [{"text": "boom"}]})
    assert failed["status"] == "error" and "boom" in failed["error"]
    nested_error = mcp_module.parse_tool_result({"status": "success", "content": [{"text": '{"status": "error", "message": "denied"}'}]})
    assert nested_error == {"status": "error", "error": "denied"}


def test_client_has_the_methods_the_tools_call():
    for method in ("get_cost_and_usage", "get_cost_forecast", "get_metric_data", "call_mcp_tool"):
        assert callable(getattr(mcp_module.mcp_client, method))


def test_disabled_server_reports_a_clear_error(monkeypatch):
    monkeypatch.setenv("MCP_DISABLED", "true")
    result = mcp_module.mcp_client.call_mcp_tool("cost-explorer", {"operation": "getCostAndUsage"})
    assert result["status"] == "error" and "disabled" in result["error"]


def test_cost_and_usage_falls_back_to_boto3(monkeypatch):
    monkeypatch.setenv("MCP_DISABLED", "true")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    ce = boto3.client("ce", region_name="us-east-1")
    expected_params = {
        "TimePeriod": {"Start": "2025-01-01", "End": "2025-01-31"},
        "Granularity": "MONTHLY",
        "Metrics": ["BlendedCost"],
        "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}],
    }
    payload = {"ResultsByTime": [{"TimePeriod": {"Start": "2025-01-01", "End": "2025-01-31"}, "Groups": [
        {"Keys": ["Amazon EC2"], "Metrics": {"BlendedCost": {"Amount": "12.5", "Unit": "USD"}}}]}]}
    with Stubber(ce) as stubber:
        stubber.add_response("get_cost_and_usage", payload, expected_params)
        monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: ce)
        result = mcp_module.mcp_client.get_cost_and_usage("2025-01-01", "2025-01-31", "MONTHLY", ["SERVICE"])
    assert result["status"] == "success"
    assert "boto3" in result["source"]
    assert result["data"]["ResultsByTime"][0]["Groups"][0]["Keys"] == ["Amazon EC2"]


def test_usage_based_optimization_tool_runs(monkeypatch):
    from aws_devops_agent.tools.aws_cost import optimization

    payload = {"ResultsByTime": [{"Groups": [
        {"Keys": ["Amazon EC2"], "Metrics": {"BlendedCost": {"Amount": "30", "Unit": "USD"}}},
        {"Keys": ["Amazon S3"], "Metrics": {"BlendedCost": {"Amount": "6", "Unit": "USD"}}}]}]}
    monkeypatch.setattr(
        optimization.mcp_client, "get_cost_and_usage",
        lambda *args, **kwargs: {"status": "success", "data": payload, "source": "stub"},
    )
    result = optimization.analyze_usage_based_optimization(time_period_days=30)
    assert result["status"] == "success"
    assert result["cost_analysis"]["total_cost"] == 36.0
    assert result["cost_analysis"]["top_services"][0][0] == "Amazon EC2"


# ---------------------------------------------------------------- AWS Config
def _stubbed_config(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    client = boto3.client("config", region_name="us-east-1")
    monkeypatch.setattr(config_compliance.boto3, "client", lambda *args, **kwargs: client)
    return client


def test_config_compliance_discovers_rules_when_none_given(monkeypatch):
    client = _stubbed_config(monkeypatch)
    with Stubber(client) as stubber:
        stubber.add_response("describe_config_rules", {"ConfigRules": [
            {"ConfigRuleName": "s3-public-read", "Source": {"Owner": "AWS", "SourceIdentifier": "S3_BUCKET_PUBLIC_READ_PROHIBITED"}}]})
        stubber.add_response(
            "get_compliance_details_by_config_rule",
            {"EvaluationResults": [{"ComplianceType": "NON_COMPLIANT", "EvaluationResultIdentifier": {
                "EvaluationResultQualifier": {"ConfigRuleName": "s3-public-read", "ResourceType": "AWS::S3::Bucket", "ResourceId": "b"}}}]},
            {"ConfigRuleName": "s3-public-read", "ComplianceTypes": ["COMPLIANT", "NON_COMPLIANT"]},
        )
        result = config_compliance.analyze_config_compliance()
        stubber.assert_no_pending_responses()
    assert result["status"] == "success"
    assert result["total_evaluations"] == 1
    assert result["rules_checked"] == ["s3-public-read"]


def test_config_compliance_without_rules_is_not_an_error(monkeypatch):
    client = _stubbed_config(monkeypatch)
    with Stubber(client) as stubber:
        stubber.add_response("describe_config_rules", {"ConfigRules": []})
        result = config_compliance.analyze_config_compliance()
    assert result["status"] == "success"
    assert result["total_evaluations"] == 0
    assert "No AWS Config rules" in result["message"]


def test_config_compliance_drops_unfilterable_type(monkeypatch):
    client = _stubbed_config(monkeypatch)
    with Stubber(client) as stubber:
        stubber.add_response(
            "get_compliance_details_by_config_rule", {"EvaluationResults": []},
            {"ConfigRuleName": "rule-a", "ComplianceTypes": ["NON_COMPLIANT"]},
        )
        result = config_compliance.analyze_config_compliance(
            config_rule_names=["rule-a"], compliance_types=["NON_COMPLIANT", "INSUFFICIENT_DATA"]
        )
        stubber.assert_no_pending_responses()
    assert result["status"] == "success"
