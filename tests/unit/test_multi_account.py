"""Offline tests for the multi-account tools: no sample data, real API shapes, safe writes."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from aws_devops_agent.tools.aws_compliance import security as compliance
from aws_devops_agent.tools.aws_cost import multi_account

CURRENT = "111111111111"
OTHER = "222222222222"


class FakeClient:
    """Answers the handful of boto3 calls the tools make, and records writes."""

    def __init__(self, account_id: str, writes: list[dict[str, Any]]) -> None:
        self.account_id = account_id
        self.writes = writes

    def get_caller_identity(self) -> dict[str, str]:
        return {"Account": self.account_id, "Arn": f"arn:aws:sts::{self.account_id}:assumed-role/Ops/agent"}

    def get_paginator(self, operation: str) -> "FakeClient":
        self.operation = operation
        return self

    def paginate(self) -> list[dict[str, Any]]:
        assert self.operation == "describe_instances"
        return [{"Reservations": [{"Instances": [{
            "InstanceId": f"i-{self.account_id[:4]}", "InstanceType": "t3.micro",
            "State": {"Name": "running"}, "Tags": [{"Key": "Name", "Value": "web"}],
        }]}]}]

    def tag_resources(self, ResourceARNList: list[str], Tags: dict[str, str]) -> dict[str, Any]:
        self.writes.append({"account": self.account_id, "arns": ResourceARNList, "tags": Tags})
        return {"FailedResourcesMap": {}}


class FakeSession:
    def __init__(self, account_id: str, writes: list[dict[str, Any]]) -> None:
        self.account_id = account_id
        self.writes = writes

    def client(self, service: str, region_name: str | None = None) -> FakeClient:
        return FakeClient(self.account_id, self.writes)


@pytest.fixture
def writes() -> list[dict[str, Any]]:
    return []


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch, writes: list[dict[str, Any]]) -> None:
    """Current account 1111...; account 2222... reachable only when a role is configured."""
    monkeypatch.delenv("CROSS_ACCOUNT_ROLES", raising=False)
    monkeypatch.delenv("CROSS_ACCOUNT_ROLE_NAME", raising=False)
    monkeypatch.delenv("ALLOW_CROSS_ACCOUNT_WRITES", raising=False)
    monkeypatch.setattr(multi_account, "_current_account_id", lambda: CURRENT)

    def session_for(account_id: str, current_account_id: str | None = None) -> FakeSession:
        if account_id != CURRENT and not multi_account._role_arn_for(account_id):
            raise PermissionError(f"No cross-account role configured for {account_id}")
        return FakeSession(account_id, writes)

    monkeypatch.setattr(multi_account, "_session_for_account", session_for)


class TestRoles:
    def test_role_name_and_arn_forms(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CROSS_ACCOUNT_ROLES", f"{OTHER}:Ops, 333333333333:arn:aws:iam::333333333333:role/Audit")
        monkeypatch.delenv("CROSS_ACCOUNT_ROLE_NAME", raising=False)

        assert multi_account._role_arn_for(OTHER) == f"arn:aws:iam::{OTHER}:role/Ops"
        assert multi_account._role_arn_for("333333333333") == "arn:aws:iam::333333333333:role/Audit"
        assert multi_account._role_arn_for("444444444444") is None

    def test_default_role_name_applies_to_any_account(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("CROSS_ACCOUNT_ROLES", raising=False)
        monkeypatch.setenv("CROSS_ACCOUNT_ROLE_NAME", "OrganizationAccountAccessRole")

        assert multi_account._role_arn_for(OTHER) == f"arn:aws:iam::{OTHER}:role/OrganizationAccountAccessRole"

    def test_invalid_account_id_is_rejected_before_any_call(self) -> None:
        with pytest.raises(ValueError):
            multi_account._session_for_account("not-an-account", CURRENT)


class TestInventory:
    def test_unreachable_account_is_an_error_entry_not_placeholder_data(self, aws: None) -> None:
        result = multi_account.list_cross_account_resources("EC2", [CURRENT, OTHER], ["us-east-1"])

        assert result["status"] == "partial"
        assert result["accounts_scanned"] == 1
        assert [r["account_id"] for r in result["resource_inventory"]] == [CURRENT]
        assert result["errors"][0]["account_id"] == OTHER
        assert "cost_per_month" not in result["resource_inventory"][0]

    def test_configured_role_reaches_the_other_account(self, aws: None, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CROSS_ACCOUNT_ROLES", f"{OTHER}:Ops")

        result = multi_account.list_cross_account_resources("EC2", regions=["us-east-1", "eu-west-1"])

        assert result["status"] == "success"
        assert result["account_summary"] == {CURRENT: 2, OTHER: 2}
        assert result["region_summary"] == {"us-east-1": 2, "eu-west-1": 2}

    def test_unsupported_resource_type(self, aws: None) -> None:
        result = multi_account.list_cross_account_resources("Kinesis")

        assert result["status"] == "error"
        assert "EC2" in result["supported_resource_types"]


class TestOperations:
    ARN = f"arn:aws:ec2:us-east-1:{CURRENT}:volume/vol-1"

    def test_unknown_operation_executes_nothing(self, aws: None, writes: list[dict[str, Any]]) -> None:
        result = multi_account.execute_cross_account_operation("patch", [CURRENT], {"patch_type": "security"})

        assert result["status"] == "error"
        assert "Nothing was executed" in result["error"]
        assert writes == []

    def test_validate_access_reports_each_account(self, aws: None) -> None:
        result = multi_account.execute_cross_account_operation("validate_access", [CURRENT, OTHER])

        assert result["status"] == "partial"
        assert result["account_results"][CURRENT]["status"] == "success"
        assert result["failed_accounts"][0]["account_id"] == OTHER
        assert result["overall_success_rate"] == 50.0

    @pytest.mark.parametrize(
        ("allow_env", "parameters"),
        [
            (None, {"dry_run": False}),   # deployment did not allow writes
            ("true", {}),                 # caller did not ask for a real run
            ("true", {"dry_run": True}),
        ],
    )
    def test_writes_are_a_dry_run_unless_both_switches_are_on(
        self, aws: None, writes: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch,
        allow_env: str | None, parameters: dict[str, Any],
    ) -> None:
        if allow_env:
            monkeypatch.setenv("ALLOW_CROSS_ACCOUNT_WRITES", allow_env)

        result = multi_account.execute_cross_account_operation(
            "tag_resources", [CURRENT], {"resource_arns": [self.ARN], "tags": {"Owner": "platform"}, **parameters}
        )

        assert result["dry_run"] is True
        assert result["account_results"][CURRENT]["status"] == "dry_run"
        assert writes == []

    def test_real_write_tags_only_the_arns_of_each_account(
        self, aws: None, writes: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ALLOW_CROSS_ACCOUNT_WRITES", "true")
        monkeypatch.setenv("CROSS_ACCOUNT_ROLES", f"{OTHER}:Ops")
        other_arn = f"arn:aws:ec2:us-east-1:{OTHER}:volume/vol-2"

        result = multi_account.execute_cross_account_operation("tag_resources", [CURRENT, OTHER], {
            "resource_arns": [self.ARN, other_arn, "arn:aws:s3:::a-bucket"],
            "tags": {"Owner": "platform"},
            "dry_run": False,
        })

        assert result["status"] == "success"
        assert result["dry_run"] is False
        assert writes == [
            {"account": CURRENT, "arns": [self.ARN], "tags": {"Owner": "platform"}},
            {"account": OTHER, "arns": [other_arn], "tags": {"Owner": "platform"}},
        ]
        assert result["unattributed_arns"]["arns"] == ["arn:aws:s3:::a-bucket"]


class TestAccountCosts:
    def test_totals_top_services_and_change_come_from_cost_explorer(self) -> None:
        periods = iter([
            {"costs": {CURRENT: {"Amazon EC2": 300.0, "Amazon S3": 50.0}, OTHER: {"AWS Lambda": 20.0}}, "source": "AWS Cost Explorer"},
            {"costs": {CURRENT: {"Amazon EC2": 175.0}}, "source": "AWS Cost Explorer"},
        ])
        accounts = {"accounts": [{"id": CURRENT, "name": "prod"}, {"id": OTHER, "name": "dev"}]}
        with patch.object(multi_account, "_costs_by_account_and_service", side_effect=lambda start, end: next(periods)), \
                patch.object(multi_account, "_list_organization_accounts", return_value=accounts):
            result = multi_account.analyze_account_costs(include_forecasts=False)

        analysis = result["account_analysis"]
        assert analysis["total_analyzed_cost"] == 370.0
        prod = analysis["account_details"][CURRENT]
        assert prod["account_name"] == "prod"
        assert prod["total_cost"] == 350.0
        assert list(prod["top_services"]) == ["Amazon EC2", "Amazon S3"]
        assert prod["change_vs_previous_period_pct"] == 100.0
        assert analysis["account_details"][OTHER]["change_vs_previous_period_pct"] is None
        assert [a["account_id"] for a in analysis["high_cost_accounts"]] == [CURRENT]
        assert analysis["significant_cost_changes"][0]["account_id"] == CURRENT
        assert "warning" not in result

    def test_cost_explorer_failure_is_an_error_not_sample_data(self) -> None:
        with patch.object(multi_account, "_costs_by_account_and_service", return_value={"error": "AccessDenied"}):
            result = multi_account.analyze_account_costs()

        assert result["status"] == "error"
        assert "AccessDenied" in result["error"]


class TestComplianceMonitoring:
    def test_each_account_is_checked_with_its_own_session(self, aws: None, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CROSS_ACCOUNT_ROLES", f"{OTHER}:Ops")
        seen: list[str] = []

        def evaluator(region: str) -> dict[str, Any]:
            account = compliance._session_var.get().account_id
            seen.append(account)
            findings = ["sg-1 exposes SSH (22) to 0.0.0.0/0"] if account == OTHER else []
            return {"findings": findings, "remediation": "Restrict ingress"}

        evaluators = {name: evaluator for name in compliance._COMPLIANCE_EVALUATORS}
        with patch.dict(compliance._COMPLIANCE_EVALUATORS, evaluators):
            result = multi_account.monitor_cross_account_compliance("PCI-DSS", {"regions": ["us-east-1"]})

        assert result["status"] == "success"
        assert set(seen) == {CURRENT, OTHER}
        assert result["compliance_status"][CURRENT]["us-east-1"]["compliance_score"] == 100.0
        assert result["compliance_status"][OTHER]["us-east-1"]["compliance_score"] == 0.0
        assert result["overall_compliance_score"] == 50.0
        assert {v["account_id"] for v in result["violations"]} == {OTHER}
        assert result["remediation_recommendations"][0]["affected_accounts"] == [OTHER]
        assert compliance._session_var.get() is None

    def test_unreachable_accounts_only_is_an_error(self, aws: None) -> None:
        result = multi_account.monitor_cross_account_compliance("SOC2", {"accounts": [OTHER]})

        assert result["status"] == "error"
        assert OTHER in result["error"]

    def test_unknown_framework(self, aws: None) -> None:
        assert multi_account.monitor_cross_account_compliance("GDPR")["status"] == "error"
