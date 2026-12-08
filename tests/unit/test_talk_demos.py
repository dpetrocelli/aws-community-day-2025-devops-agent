"""Offline tests for the demos shown in the talk (see "What the talk showed" in the README)."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from aws_devops_agent.main import AWSDevOpsAgentV2
from aws_devops_agent.tools.aws_cdk.cdk_analysis import generate_cdk_optimization_report
from aws_devops_agent.tools.aws_compliance import security as compliance
from aws_devops_agent.tools.aws_cost import multi_account
from aws_devops_agent.tools.aws_iac.terraform import analyze_terraform_configuration
from aws_devops_agent.tools.aws_terraform.terraform_analysis import (
    _calculate_single_resource_cost,
    analyze_terraform_project,
)
from aws_devops_agent.tools.github import integration

REPO_ROOT = Path(__file__).resolve().parents[2]
TERRAFORM_DEMO = str(REPO_ROOT / "examples" / "terraform-demo")
CDK_DEMO = str(REPO_ROOT / "examples" / "cdk-demo")


# --------------------------------------------------------------------------
# Terraform
# --------------------------------------------------------------------------
class TestTerraformDemo:
    def test_plan_analysis_finds_the_planted_problems(self) -> None:
        result = analyze_terraform_project(TERRAFORM_DEMO)

        assert result["status"] == "success"
        data = result["data"]
        assert data["resources_summary"]["total_resources"] == 11

        issues = " | ".join(issue["issue"] for issue in data["security_analysis"]["issues"])
        assert "SSH (22)" in issues
        assert "publicly accessible" in issues
        assert "not encrypted" in issues
        assert data["security_analysis"]["security_score"] < 50

        assert float(data["cost_analysis"]["total_monthly_cost"].lstrip("$")) > 1000

    def test_static_analysis_needs_no_terraform_binary(self) -> None:
        result = analyze_terraform_configuration(TERRAFORM_DEMO)

        assert result["status"] == "success"
        assert result["summary"]["total_files_analyzed"] == 1
        issues = " | ".join(issue["issue"] for issue in result["security_issues"])
        assert "open to the internet" in issues
        assert "Hardcoded credential" in issues
        assert result["cost_optimization_opportunities"]

    @pytest.mark.parametrize(
        ("resource_type", "values", "expected"),
        [
            ("aws_instance", {"instance_type": "t3.micro"}, 7.59),
            ("aws_instance", {"instance_type": "m5.2xlarge"}, 280.32),
            ("aws_ebs_volume", {"size": 500, "type": "gp2"}, 50.0),
            ("aws_db_subnet_group", {}, 0.0),
            ("aws_vpc", {}, 0.0),
        ],
    )
    def test_price_estimates(self, resource_type: str, values: dict[str, Any], expected: float) -> None:
        assert _calculate_single_resource_cost(resource_type, values, "us-east-1") == pytest.approx(expected, abs=0.01)


# --------------------------------------------------------------------------
# CDK
# --------------------------------------------------------------------------
class TestCdkDemo:
    def test_report_uses_committed_cdk_out_without_cdk_cli(self) -> None:
        with patch("aws_devops_agent.tools.aws_cdk.cdk_analysis.shutil.which", return_value=None):
            report = generate_cdk_optimization_report(CDK_DEMO)

        assert report["status"] == "success"
        assert report["executive_summary"]["total_stacks"] == 1
        assert report["executive_summary"]["security_findings"] >= 1
        assert report["cost_optimization"]["current_estimated_cost"] > 0

    def test_missing_cli_and_no_cdk_out_is_a_clear_error(self, tmp_path: Path) -> None:
        (tmp_path / "cdk.json").write_text("{}")
        with patch("aws_devops_agent.tools.aws_cdk.cdk_analysis.shutil.which", return_value=None):
            report = generate_cdk_optimization_report(str(tmp_path))

        assert report["status"] == "error"
        assert "npm install -g aws-cdk" in report["suggestion"]


# --------------------------------------------------------------------------
# GitHub pull requests
# --------------------------------------------------------------------------
class FakeGitHubClient:
    """Stands in for the Strands MCPClient connected to the GitHub MCP server."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __enter__(self) -> "FakeGitHubClient":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def call_tool_sync(self, tool_use_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, arguments))
        payload = '{"number": 7, "html_url": "https://github.com/acme/infra/pull/7"}' if name == "create_pull_request" else "{}"
        return {"status": "success", "content": [{"text": payload}]}


class FakeMcp:
    def __init__(self, client: FakeGitHubClient) -> None:
        self.client = client

    def get_github_client(self) -> FakeGitHubClient:
        return self.client


class TestPullRequests:
    def test_without_token_it_is_a_dry_run(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        monkeypatch.delenv("GITHUB_PERSONAL_ACCESS_TOKEN", raising=False)
        monkeypatch.chdir(tmp_path)  # no project config file with a token here
        client = FakeGitHubClient()

        with patch.object(integration, "mcp_client", FakeMcp(client)):
            result = integration.create_optimization_pull_request("acme/infra", "Security fixes", "Close port 22")

        assert result["status"] == "dry_run"
        assert client.calls == []
        assert result["pull_request_preview"]["title"] == "Security fixes"
        assert len(result["would_do"]) == 3

    def test_dry_run_flag_wins_over_a_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "test-token")
        monkeypatch.setenv("GITHUB_DRY_RUN", "true")
        client = FakeGitHubClient()

        with patch.object(integration, "mcp_client", FakeMcp(client)):
            result = integration.create_optimization_pull_request("acme/infra", "t", "d")

        assert result["status"] == "dry_run"
        assert client.calls == []

    def test_with_token_it_creates_branch_commit_and_pull_request(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "test-token")
        monkeypatch.delenv("GITHUB_DRY_RUN", raising=False)
        client = FakeGitHubClient()

        with patch.object(integration, "mcp_client", FakeMcp(client)):
            result = integration.create_optimization_pull_request(
                "acme/infra", "Security fixes", "Close port 22", head_branch="security-fixes"
            )

        assert result["status"] == "success"
        assert result["pr_number"] == 7
        assert result["pr_url"] == "https://github.com/acme/infra/pull/7"
        assert [name for name, _ in client.calls] == ["create_branch", "create_or_update_file", "create_pull_request"]
        assert client.calls[1][1]["branch"] == "security-fixes"
        assert client.calls[2][1] == {
            "owner": "acme", "repo": "infra", "title": "Security fixes",
            "body": "Close port 22", "head": "security-fixes", "base": "main",
        }

    def test_update_iac_never_targets_the_default_branch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "test-token")
        monkeypatch.delenv("GITHUB_DRY_RUN", raising=False)
        client = FakeGitHubClient()

        with patch.object(integration, "mcp_client", FakeMcp(client)):
            result = integration.update_iac_via_github("acme/infra", "main.tf", "# fixed", "Fix SG", branch="main")

        assert result["status"] == "success"
        assert result["branch"].startswith("iac-update-")
        assert client.calls[1][1]["branch"] == result["branch"]

    def test_write_tools_refuse_when_the_message_was_not_a_confirmed_write_request(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "test-token")
        monkeypatch.delenv("GITHUB_DRY_RUN", raising=False)
        client = FakeGitHubClient()
        monkeypatch.setattr(integration, "_write_consent", False)

        with patch.object(integration, "mcp_client", FakeMcp(client)):
            pull_request = integration.create_optimization_pull_request("acme/infra", "t", "d")
            update = integration.update_iac_via_github("acme/infra", "main.tf", "x", "msg")

        assert pull_request["status"] == update["status"] == "consent_required"
        assert client.calls == []

    def test_bad_repository_name(self) -> None:
        assert integration.create_optimization_pull_request("not-a-repo", "t", "d")["status"] == "error"


# --------------------------------------------------------------------------
# Consent before write actions
# --------------------------------------------------------------------------
class RecordingAgent:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def __call__(self, message: str) -> str:
        self.messages.append(message)
        return "done"


@pytest.fixture
def bare_agent() -> AWSDevOpsAgentV2:
    agent = object.__new__(AWSDevOpsAgentV2)  # skip __init__: no model, no AWS
    agent.agent = RecordingAgent()
    return agent


class TestConsent:
    @pytest.mark.parametrize("message", [
        "Analyze my AWS costs for the last 30 days",
        "Validate my Terraform configuration",
        "Generate a CDK optimization report for my project",
        "Suggest cost effective alternatives and explain what changed",
        "Check my AWS infrastructure for SOC2 compliance",
    ])
    def test_read_only_talk_prompts_pass(self, bare_agent: AWSDevOpsAgentV2, message: str) -> None:
        assert bare_agent._check_message_safety(message)["safe"] is True

    @pytest.mark.parametrize("message", [
        "Create a pull request with security improvements",
        "Create a pull request with cost optimization recommendations",
        "open a PR",
        "deploy the stack",
        "terraform apply this",
    ])
    def test_write_prompts_need_consent(self, bare_agent: AWSDevOpsAgentV2, message: str) -> None:
        assert bare_agent._check_message_safety(message)["safe"] is False

    async def test_unconfirmed_write_request_never_reaches_the_model(self, bare_agent: AWSDevOpsAgentV2) -> None:
        response = await bare_agent.chat("Create a pull request with security improvements")

        assert "SAFETY CHECK FAILED" in response
        assert bare_agent.agent.messages == []

    async def test_confirmed_write_request_reaches_the_model(self, bare_agent: AWSDevOpsAgentV2) -> None:
        response = await bare_agent.chat("Create a pull request with security improvements", confirmed=True)

        assert response == "done"
        assert "explicitly confirmed" in bare_agent.agent.messages[0]

    async def test_confirmed_request_gets_one_follow_up_when_no_write_tool_was_called(
        self, bare_agent: AWSDevOpsAgentV2
    ) -> None:
        await bare_agent.chat("Create a pull request with security improvements", confirmed=True)

        assert len(bare_agent.agent.messages) == 2
        assert "create_optimization_pull_request" in bare_agent.agent.messages[1]

    async def test_no_follow_up_when_the_write_tool_was_called(
        self, bare_agent: AWSDevOpsAgentV2, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("GITHUB_DRY_RUN", "true")
        messages: list[str] = []

        def model(message: str) -> str:
            messages.append(message)
            integration.create_optimization_pull_request("acme/infra", "t", "d")
            return "done"

        bare_agent.agent = model
        await bare_agent.chat("Create a pull request with security improvements", confirmed=True)

        assert len(messages) == 1

    async def test_read_only_request_never_gets_a_follow_up(self, bare_agent: AWSDevOpsAgentV2) -> None:
        await bare_agent.chat("Analyze my AWS costs for the last 30 days", confirmed=True)

        assert len(bare_agent.agent.messages) == 1

    async def test_consent_is_scoped_to_the_message(self, bare_agent: AWSDevOpsAgentV2) -> None:
        seen: list[object] = []
        bare_agent.agent = lambda message: seen.append(integration._write_consent) or "done"

        await bare_agent.chat("Analyze my AWS costs for the last 30 days")
        await bare_agent.chat("Create a pull request with security improvements", confirmed=True)
        await bare_agent.chat("Analyze my AWS costs for the last 30 days", confirmed=True)

        # the confirmed request is seen twice: the request itself and its follow-up
        assert seen == [False, True, True, False]
        assert integration._write_consent is None


# --------------------------------------------------------------------------
# Compliance and multi-account
# --------------------------------------------------------------------------
class TestCompliance:
    def test_score_comes_from_evaluated_controls(self) -> None:
        evaluators = {
            "network_security": lambda region: {"findings": ["sg-1 exposes SSH (22) to 0.0.0.0/0"], "remediation": "Restrict"},
            "encryption_at_rest": lambda region: {"findings": [], "remediation": "Encrypt"},
            "public_storage": lambda region: {"findings": [], "remediation": "Block"},
            "encryption_in_transit": lambda region: {"findings": [], "remediation": "TLS"},
            "audit_logging": lambda region: (_ for _ in ()).throw(RuntimeError("AccessDenied")),
            "access_controls": lambda region: {"findings": [], "remediation": "MFA"},
        }
        with patch.dict(compliance._COMPLIANCE_EVALUATORS, evaluators, clear=True):
            result = compliance.check_compliance_standards("SOC2")

        assert result["status"] == "success"
        assert result["compliant_controls"] == 4
        assert result["non_compliant_controls"] == 1
        assert result["not_evaluated_controls"] == 1
        assert result["overall_compliance_score"] == 80.0
        assert result["remediation_actions"] == ["Restrict"]

    @pytest.mark.parametrize("standard", ["SOC2", "HIPAA", "PCI-DSS", "ISO27001"])
    def test_every_control_has_an_evaluator(self, standard: str) -> None:
        with patch.dict(compliance._COMPLIANCE_EVALUATORS, {
            name: (lambda region: {"findings": [], "remediation": ""}) for name in compliance._COMPLIANCE_EVALUATORS
        }):
            result = compliance.check_compliance_standards(standard)

        assert result["not_evaluated_controls"] == 0
        assert result["overall_compliance_score"] == 100.0

    def test_unknown_standard(self) -> None:
        assert compliance.check_compliance_standards("GDPR")["status"] == "error"


class TestOrganizationCosts:
    def test_costs_come_from_cost_explorer_not_from_samples(self) -> None:
        accounts = {
            "organization_id": "o-test",
            "source": "AWS Organizations",
            "accounts": [{"id": "111111111111", "name": "prod", "status": "ACTIVE"},
                         {"id": "222222222222", "name": "dev", "status": "ACTIVE"}],
        }
        grouped = {
            "LINKED_ACCOUNT": {"costs": {"111111111111": 120.5}, "source": "AWS Cost Explorer"},
            "SERVICE": {"costs": {"Amazon EC2": 100.0, "AWS Support": 20.5}, "source": "AWS Cost Explorer"},
            "REGION": {"costs": {"us-east-1": 120.5}, "source": "AWS Cost Explorer"},
        }
        with patch.object(multi_account, "_list_organization_accounts", return_value=accounts), \
                patch.object(multi_account, "_costs_grouped_by", side_effect=lambda dimension, start, end: grouped[dimension]):
            result = multi_account.get_organization_costs(include_support=False)

        costs = result["organization_costs"]
        assert costs["total_organization_cost"] == 120.5
        assert costs["costs_by_account"]["222222222222"] == {"cost": 0.0, "name": "dev"}
        assert costs["costs_by_service"] == {"Amazon EC2": 100.0}
        assert "warning" not in result

    def test_zero_cost_is_flagged(self) -> None:
        accounts = {"organization_id": None, "source": "STS (current account only)",
                    "accounts": [{"id": "111111111111", "name": "current account", "status": "ACTIVE"}]}
        empty = {"costs": {}, "source": "AWS Cost Explorer"}
        with patch.object(multi_account, "_list_organization_accounts", return_value=accounts), \
                patch.object(multi_account, "_costs_grouped_by", return_value=empty):
            result = multi_account.get_organization_costs()

        assert result["organization_costs"]["total_organization_cost"] == 0
        assert "do not invent figures" in result["warning"]
