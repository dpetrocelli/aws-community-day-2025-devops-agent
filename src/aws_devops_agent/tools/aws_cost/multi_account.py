"""
AWS Multi-Account Management Tools
Cross-account operations and organization-wide management
"""

import json
import os
import re
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
from strands import tool


_REGION_KEY = re.compile(r"^([a-z]{2}(-[a-z]+)+-\d|global|NoRegion)$")


def _region() -> str:
    return os.getenv("AWS_DEFAULT_REGION") or os.getenv("AWS_REGION") or "us-east-1"


def _list_organization_accounts() -> Dict[str, Any]:
    """
    Member accounts from AWS Organizations. When the caller is not in an organization
    (or lacks organizations:ListAccounts) it falls back to the caller's own account.
    """
    import boto3

    try:
        organizations = boto3.client("organizations", region_name="us-east-1")
        accounts = []
        for page in organizations.get_paginator("list_accounts").paginate():
            accounts.extend(
                {"id": account["Id"], "name": account.get("Name", ""), "status": account.get("Status", "")}
                for account in page.get("Accounts", [])
            )
        organization_id = organizations.describe_organization().get("Organization", {}).get("Id")
        return {"organization_id": organization_id, "accounts": accounts, "source": "AWS Organizations"}
    except Exception as org_error:
        try:
            account_id = boto3.client("sts", region_name=_region()).get_caller_identity()["Account"]
        except Exception as sts_error:
            return {"organization_id": None, "accounts": [], "source": "none",
                    "error": f"Organizations: {org_error}; STS: {sts_error}"}
        return {
            "organization_id": None,
            "accounts": [{"id": account_id, "name": "current account", "status": "ACTIVE"}],
            "source": "STS (current account only)",
            "note": f"AWS Organizations not available: {org_error}",
        }


def _costs_grouped_by(dimension: str, start_date: str, end_date: str) -> Dict[str, Any]:
    """Cost Explorer totals grouped by one dimension: {"costs": {key: amount}} or {"error": ...}."""
    from ...mcp_clients.mcp_client import mcp_client

    response = mcp_client.get_cost_and_usage(start_date, end_date, "MONTHLY", [dimension], ["UnblendedCost"])
    if response.get("status") != "success":
        return {"error": response.get("error", "Cost Explorer query failed")}

    totals: Dict[str, float] = {}
    for period in response.get("data", {}).get("ResultsByTime", []):
        for group in period.get("Groups", []):
            key = (group.get("Keys") or ["unknown"])[0]
            amount = float(group.get("Metrics", {}).get("UnblendedCost", {}).get("Amount", 0) or 0)
            totals[key] = round(totals.get(key, 0.0) + amount, 2)
    return {"costs": totals, "source": response.get("source", "AWS Cost Explorer")}


@tool
def get_organization_costs(
    time_period_days: int = 30,
    group_by: str = "LINKED_ACCOUNT",
    include_support: bool = True
) -> Dict[str, Any]:
    """
    Get AWS Organizations consolidated billing costs across all member accounts

    Args:
        time_period_days: Days of cost data to retrieve
        group_by: Kept for compatibility; costs are always returned by account, service and region
        include_support: Whether to include support costs

    Returns:
        Dict containing the organization-wide cost breakdown from Cost Explorer
    """
    try:
        start_date = (datetime.now() - timedelta(days=time_period_days)).strftime('%Y-%m-%d')
        end_date = datetime.now().strftime('%Y-%m-%d')

        organization = _list_organization_accounts()
        account_names = {account["id"]: account["name"] for account in organization["accounts"]}

        by_account = _costs_grouped_by("LINKED_ACCOUNT", start_date, end_date)
        if "error" in by_account:
            return {
                "status": "error",
                "error": f"Organization cost analysis failed: {by_account['error']}",
                "accounts": organization["accounts"],
                "suggestion": "Use the management account (or a delegated one) with Cost Explorer enabled",
            }
        by_service = _costs_grouped_by("SERVICE", start_date, end_date)
        by_region = _costs_grouped_by("REGION", start_date, end_date)

        costs_by_service = by_service.get("costs", {})
        if not include_support:
            costs_by_service = {k: v for k, v in costs_by_service.items() if "support" not in k.lower()}

        # Keep real account IDs only (an emulator with canned Cost Explorer answers
        # returns the same groups whatever the requested dimension)
        account_costs = {key: cost for key, cost in by_account["costs"].items() if key.isdigit() and len(key) == 12}
        costs_by_account = {
            account_id: {"cost": cost, "name": account_names.get(account_id, "")}
            for account_id, cost in account_costs.items()
        }
        for account in organization["accounts"]:
            costs_by_account.setdefault(account["id"], {"cost": 0.0, "name": account["name"]})

        total = round(sum(account_costs.values()) or sum(by_service.get("costs", {}).values()), 2)
        result = {
            "status": "success",
            "data_source": f"{by_account['source']} + {organization['source']}",
            "organization_costs": {
                "analysis_timestamp": datetime.now().isoformat(),
                "time_period": f"{start_date} to {end_date}",
                "organization_id": organization.get("organization_id"),
                "accounts_in_organization": len(organization["accounts"]),
                "total_organization_cost": total,
                "currency": "USD",
                "costs_by_account": costs_by_account,
                "costs_by_service": dict(sorted(costs_by_service.items(), key=lambda item: -item[1])),
                "costs_by_region": {
                    key: cost for key, cost in by_region.get("costs", {}).items()
                    if _REGION_KEY.match(key)
                },
            },
        }
        if organization.get("note"):
            result["note"] = organization["note"]
        if total == 0:
            result["warning"] = (
                "Cost Explorer returned no cost for this period. That is expected in a new account "
                "or a local emulator; do not invent figures."
            )
        return result

    except Exception as e:
        return {
            "status": "error",
            "error": f"Organization cost analysis failed: {str(e)}",
            "suggestion": "Ensure you're in the master account with billing permissions"
        }


# --------------------------------------------------------------------------
# Cross-account access
# --------------------------------------------------------------------------
DEFAULT_SESSION_NAME = "aws-devops-agent"
_ACCOUNT_ID = re.compile(r"^\d{12}$")


def _cross_account_roles() -> Dict[str, str]:
    """CROSS_ACCOUNT_ROLES="111111111111:RoleName,222222222222:arn:aws:iam::...:role/Name" as a dict."""
    roles: Dict[str, str] = {}
    for entry in os.getenv("CROSS_ACCOUNT_ROLES", "").split(","):
        account, _, role = entry.strip().partition(":")
        if account and role:
            roles[account] = role
    return roles


def _current_account_id() -> str:
    import boto3

    return boto3.client("sts", region_name=_region()).get_caller_identity()["Account"]


def _role_arn_for(account_id: str) -> Optional[str]:
    """Role to assume in an account: its CROSS_ACCOUNT_ROLES entry, else CROSS_ACCOUNT_ROLE_NAME."""
    role = _cross_account_roles().get(account_id) or os.getenv("CROSS_ACCOUNT_ROLE_NAME", "").strip()
    if not role:
        return None
    return role if role.startswith("arn:") else f"arn:aws:iam::{account_id}:role/{role}"


def _session_for_account(account_id: str, current_account_id: Optional[str] = None) -> Any:
    """
    boto3 session for an account: the default credentials for the current account, an
    assumed role for any other. Raises PermissionError when no role is configured.
    """
    import boto3

    if not _ACCOUNT_ID.match(account_id or ""):
        raise ValueError(f"'{account_id}' is not a 12-digit AWS account ID")
    if account_id == (current_account_id or _current_account_id()):
        return boto3.Session()

    role_arn = _role_arn_for(account_id)
    if not role_arn:
        raise PermissionError(
            f"No cross-account role configured for {account_id}. Set CROSS_ACCOUNT_ROLES="
            f"{account_id}:<role name or ARN> or CROSS_ACCOUNT_ROLE_NAME=<role present in every account>"
        )
    credentials = boto3.client("sts", region_name=_region()).assume_role(
        RoleArn=role_arn, RoleSessionName=DEFAULT_SESSION_NAME
    )["Credentials"]
    return boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
    )


def _default_account_ids() -> List[str]:
    """Accounts to work on when none are given: the current one plus those with a configured role."""
    accounts = [_current_account_id()]
    accounts.extend(account for account in _cross_account_roles() if account not in accounts)
    return accounts


def _short_error(error: Exception) -> str:
    text = str(error).strip()
    return text.splitlines()[0][:300] if text else type(error).__name__


# --------------------------------------------------------------------------
# Per-account costs
# --------------------------------------------------------------------------
def _costs_by_account_and_service(start_date: str, end_date: str) -> Dict[str, Any]:
    """{"costs": {account_id: {service: amount}}} from Cost Explorer, or {"error": ...}."""
    from ...mcp_clients.mcp_client import mcp_client

    response = mcp_client.get_cost_and_usage(
        start_date, end_date, "MONTHLY", ["LINKED_ACCOUNT", "SERVICE"], ["UnblendedCost"]
    )
    if response.get("status") != "success":
        return {"error": response.get("error", "Cost Explorer query failed")}

    costs: Dict[str, Dict[str, float]] = {}
    for period in response.get("data", {}).get("ResultsByTime", []):
        for group in period.get("Groups", []):
            keys = group.get("Keys") or []
            if len(keys) < 2 or not (keys[0].isdigit() and len(keys[0]) == 12):
                continue
            amount = float(group.get("Metrics", {}).get("UnblendedCost", {}).get("Amount", 0) or 0)
            services = costs.setdefault(keys[0], {})
            services[keys[1]] = round(services.get(keys[1], 0.0) + amount, 2)
    return {"costs": costs, "source": response.get("source", "AWS Cost Explorer")}


@tool
def analyze_account_costs(
    account_ids: List[str] = None,
    time_period_days: int = 30,
    cost_threshold: float = 100.0,
    include_forecasts: bool = True
) -> Dict[str, Any]:
    """
    Analyze the cost of AWS accounts with Cost Explorer: total, top services, daily
    average and change against the previous period of the same length.

    Run it from the management account (or a delegated one) to see linked accounts.

    Args:
        account_ids: Account IDs to analyze (if None, every account with cost in the period)
        time_period_days: Days of historical cost data to analyze
        cost_threshold: Accounts above this total are flagged for review
        include_forecasts: Whether to include the Cost Explorer forecast for the next 30 days

    Returns:
        Dict containing per-account cost analysis
    """
    try:
        today = datetime.now().date()
        start = today - timedelta(days=time_period_days)
        previous_start = start - timedelta(days=time_period_days)

        current = _costs_by_account_and_service(start.isoformat(), today.isoformat())
        if "error" in current:
            return {
                "status": "error",
                "error": f"Account cost analysis failed: {current['error']}",
                "suggestion": "Check AWS credentials and that Cost Explorer is enabled",
            }
        previous = _costs_by_account_and_service(previous_start.isoformat(), start.isoformat())
        previous_costs = previous.get("costs", {})
        names = {account["id"]: account["name"] for account in _list_organization_accounts()["accounts"]}

        targets = account_ids or sorted(current["costs"])
        account_details: Dict[str, Any] = {}
        high_cost_accounts = []
        cost_changes = []
        for account_id in targets:
            services = current["costs"].get(account_id, {})
            total = round(sum(services.values()), 2)
            previous_total = round(sum(previous_costs.get(account_id, {}).values()), 2)
            change_pct = round((total - previous_total) / previous_total * 100, 1) if previous_total else None
            details = {
                "account_name": names.get(account_id, ""),
                "total_cost": total,
                "daily_average": round(total / max(time_period_days, 1), 2),
                "top_services": dict(sorted(services.items(), key=lambda item: -item[1])[:5]),
                "previous_period_cost": previous_total if "costs" in previous else None,
                "change_vs_previous_period_pct": change_pct,
            }
            account_details[account_id] = details
            if total > cost_threshold:
                high_cost_accounts.append({"account_id": account_id, "account_name": details["account_name"], "total_cost": total})
            if change_pct is not None and abs(change_pct) >= 20:
                cost_changes.append({
                    "account_id": account_id,
                    "change_pct": change_pct,
                    "description": f"Cost {'increased' if change_pct > 0 else 'decreased'} {abs(change_pct)}% against the previous {time_period_days} days",
                })

        analysis: Dict[str, Any] = {
            "analysis_timestamp": datetime.now().isoformat(),
            "time_period": f"{start.isoformat()} to {today.isoformat()}",
            "accounts_analyzed": len(targets),
            "cost_threshold": cost_threshold,
            "total_analyzed_cost": round(sum(d["total_cost"] for d in account_details.values()), 2),
            "currency": "USD",
            "account_details": account_details,
            "high_cost_accounts": sorted(high_cost_accounts, key=lambda item: -item["total_cost"]),
            "significant_cost_changes": cost_changes,
        }

        if include_forecasts:
            from ...mcp_clients.mcp_client import mcp_client

            forecast = mcp_client.get_cost_forecast(
                (today + timedelta(days=1)).isoformat(), (today + timedelta(days=31)).isoformat(), "UNBLENDED_COST"
            )
            if forecast.get("status") == "success":
                amount = forecast.get("data", {}).get("Total", {}).get("Amount")
                analysis["forecast_next_30_days"] = {
                    "scope": "all accounts visible to these credentials",
                    "amount": round(float(amount), 2) if amount is not None else None,
                }
            else:
                analysis["forecast_next_30_days"] = {"error": _short_error(Exception(forecast.get("error", "unavailable")))}

        result = {"status": "success", "data_source": current["source"], "account_analysis": analysis}
        if analysis["total_analyzed_cost"] == 0:
            result["warning"] = (
                "Cost Explorer returned no cost for these accounts in this period. "
                "Do not invent figures."
            )
        return result

    except Exception as e:
        return {"status": "error", "error": f"Account cost analysis failed: {_short_error(e)}"}


# --------------------------------------------------------------------------
# Cross-account inventory
# --------------------------------------------------------------------------
def _tags(tag_list: Optional[List[Dict[str, str]]]) -> Dict[str, str]:
    return {tag.get("Key", ""): tag.get("Value", "") for tag in tag_list or []}


def _list_ec2(session: Any, region: str) -> List[Dict[str, Any]]:
    resources = []
    for page in session.client("ec2", region_name=region).get_paginator("describe_instances").paginate():
        for reservation in page.get("Reservations", []):
            for instance in reservation.get("Instances", []):
                resources.append({
                    "resource_id": instance["InstanceId"],
                    "instance_type": instance.get("InstanceType"),
                    "state": instance.get("State", {}).get("Name"),
                    "tags": _tags(instance.get("Tags")),
                })
    return resources


def _list_ebs(session: Any, region: str) -> List[Dict[str, Any]]:
    resources = []
    for page in session.client("ec2", region_name=region).get_paginator("describe_volumes").paginate():
        for volume in page.get("Volumes", []):
            resources.append({
                "resource_id": volume["VolumeId"],
                "size_gb": volume.get("Size"),
                "volume_type": volume.get("VolumeType"),
                "state": volume.get("State"),
                "encrypted": volume.get("Encrypted"),
                "attached": bool(volume.get("Attachments")),
            })
    return resources


def _list_rds(session: Any, region: str) -> List[Dict[str, Any]]:
    resources = []
    for page in session.client("rds", region_name=region).get_paginator("describe_db_instances").paginate():
        for db in page.get("DBInstances", []):
            resources.append({
                "resource_id": db["DBInstanceIdentifier"],
                "instance_class": db.get("DBInstanceClass"),
                "engine": db.get("Engine"),
                "state": db.get("DBInstanceStatus"),
                "multi_az": db.get("MultiAZ"),
                "encrypted": db.get("StorageEncrypted"),
                "publicly_accessible": db.get("PubliclyAccessible"),
            })
    return resources


def _list_lambda(session: Any, region: str) -> List[Dict[str, Any]]:
    resources = []
    for page in session.client("lambda", region_name=region).get_paginator("list_functions").paginate():
        for function in page.get("Functions", []):
            resources.append({
                "resource_id": function["FunctionName"],
                "runtime": function.get("Runtime"),
                "memory_mb": function.get("MemorySize"),
                "last_modified": function.get("LastModified"),
            })
    return resources


def _list_s3(session: Any, region: str) -> List[Dict[str, Any]]:
    buckets = session.client("s3", region_name=region).list_buckets().get("Buckets", [])
    return [{"resource_id": bucket["Name"], "created": str(bucket.get("CreationDate", ""))} for bucket in buckets]


_RESOURCE_LISTERS = {"EC2": _list_ec2, "EBS": _list_ebs, "RDS": _list_rds, "LAMBDA": _list_lambda, "S3": _list_s3}
_GLOBAL_RESOURCE_TYPES = {"S3"}  # listed once per account, not once per region


@tool
def list_cross_account_resources(resource_type: str, account_ids: List[str] = None, regions: List[str] = None) -> Dict[str, Any]:
    """
    List resources of one type across AWS accounts and regions (read-only).

    Other accounts are reached by assuming the role configured in CROSS_ACCOUNT_ROLES
    or CROSS_ACCOUNT_ROLE_NAME. Accounts that cannot be reached are reported in
    "errors"; they are never filled with placeholder data.

    Args:
        resource_type: EC2, EBS, RDS, S3 or Lambda
        account_ids: AWS account IDs (if None: the current account plus those in CROSS_ACCOUNT_ROLES)
        regions: AWS regions (if None: the configured region)

    Returns:
        Dict containing the cross-account resource inventory
    """
    try:
        kind = (resource_type or "").upper()
        lister = _RESOURCE_LISTERS.get(kind)
        if lister is None:
            return {
                "status": "error",
                "error": f"Unsupported resource type: {resource_type}",
                "supported_resource_types": sorted(_RESOURCE_LISTERS),
            }

        current_account = _current_account_id()
        account_ids = account_ids or _default_account_ids()
        regions = regions or [_region()]
        scan_regions = regions[:1] if kind in _GLOBAL_RESOURCE_TYPES else regions

        inventory: List[Dict[str, Any]] = []
        account_summary: Dict[str, int] = {}
        region_summary: Dict[str, int] = {}
        errors: List[Dict[str, str]] = []

        for account_id in account_ids:
            try:
                session = _session_for_account(account_id, current_account)
            except Exception as e:
                errors.append({"account_id": account_id, "error": _short_error(e)})
                continue
            account_summary[account_id] = 0
            for region in scan_regions:
                try:
                    resources = lister(session, region)
                except Exception as e:
                    errors.append({"account_id": account_id, "region": region, "error": _short_error(e)})
                    continue
                for resource in resources:
                    inventory.append({"resource_type": kind, "account_id": account_id, "region": region, **resource})
                account_summary[account_id] += len(resources)
                region_summary[region] = region_summary.get(region, 0) + len(resources)

        if errors and not account_summary:
            status = "error"
        elif errors:
            status = "partial"
        else:
            status = "success"
        result: Dict[str, Any] = {
            "status": status,
            "data_source": "AWS APIs (live, read-only)",
            "resource_type": kind,
            "scan_timestamp": datetime.now().isoformat(),
            "accounts_requested": len(account_ids),
            "accounts_scanned": len(account_summary),
            "regions_scanned": len(scan_regions),
            "total_resources_found": len(inventory),
            "resource_inventory": inventory,
            "account_summary": account_summary,
            "region_summary": region_summary,
            "errors": errors,
        }
        if status == "error":
            result["error"] = "No account could be scanned: " + "; ".join(e["error"] for e in errors[:3])
        return result

    except Exception as e:
        return {"status": "error", "error": f"Cross-account resource listing failed: {_short_error(e)}"}


# --------------------------------------------------------------------------
# Cross-account operations
# --------------------------------------------------------------------------
SUPPORTED_OPERATIONS = {
    "validate_access": "Read-only. Checks that each account can be reached with the configured role",
    "tag_resources": 'Write. parameters: {"resource_arns": [...], "tags": {...}, "region": "..."}',
}


def _writes_allowed() -> bool:
    return os.getenv("ALLOW_CROSS_ACCOUNT_WRITES", "").strip().lower() in ("1", "true", "yes")


def _arn_account(arn: str) -> str:
    """Account ID field of an ARN ("" for ARNs without one, such as S3 buckets)."""
    parts = arn.split(":")
    return parts[4] if len(parts) > 5 else ""


def _tag_resources(session: Any, account_id: str, parameters: Dict[str, Any], dry_run: bool) -> Dict[str, Any]:
    arns = [arn for arn in parameters.get("resource_arns") or [] if _arn_account(arn) == account_id]
    tags = parameters.get("tags") or {}
    if not tags:
        return {"status": "error", "error": 'tag_resources needs parameters["tags"]'}
    if not arns:
        return {"status": "skipped", "reason": "No resource ARN of this account in parameters[\"resource_arns\"]"}
    if dry_run:
        return {"status": "dry_run", "would_tag": arns, "tags": tags}

    region = parameters.get("region") or _region()
    client = session.client("resourcegroupstaggingapi", region_name=region)
    failed: Dict[str, Any] = {}
    for start in range(0, len(arns), 20):  # API limit: 20 ARNs per call
        response = client.tag_resources(ResourceARNList=arns[start:start + 20], Tags=tags)
        failed.update(response.get("FailedResourcesMap", {}))
    return {
        "status": "error" if failed else "success",
        "tagged": [arn for arn in arns if arn not in failed],
        "failed": {arn: info.get("ErrorMessage", "") for arn, info in failed.items()},
        "tags": tags,
    }


@tool
def execute_cross_account_operation(operation: str, target_accounts: List[str], parameters: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Run one supported operation in several AWS accounts.

    Operations:
      validate_access  Read-only: confirm each account is reachable (role assumption works).
      tag_resources    Write: apply parameters["tags"] to parameters["resource_arns"].

    Write operations are a dry run unless parameters["dry_run"] is false AND the
    deployment sets ALLOW_CROSS_ACCOUNT_WRITES=true. Only call a write operation
    when the user explicitly asked for it.

    Args:
        operation: validate_access or tag_resources
        target_accounts: List of target AWS account IDs
        parameters: Operation parameters

    Returns:
        Dict containing the result per account
    """
    try:
        parameters = parameters or {}
        if operation not in SUPPORTED_OPERATIONS:
            return {
                "status": "error",
                "error": f"Unsupported operation: {operation}. Nothing was executed.",
                "supported_operations": SUPPORTED_OPERATIONS,
            }
        if not target_accounts:
            return {"status": "error", "error": "target_accounts is empty"}

        is_write = operation == "tag_resources"
        dry_run = is_write and (parameters.get("dry_run", True) is not False or not _writes_allowed())
        current_account = _current_account_id()

        account_results: Dict[str, Any] = {}
        failed_accounts = []
        for account_id in target_accounts:
            try:
                session = _session_for_account(account_id, current_account)
                if operation == "validate_access":
                    identity = session.client("sts", region_name=_region()).get_caller_identity()
                    account_results[account_id] = {"status": "success", "caller_arn": identity.get("Arn")}
                else:
                    account_results[account_id] = _tag_resources(session, account_id, parameters, dry_run)
            except Exception as e:
                account_results[account_id] = {"status": "error", "error": _short_error(e)}
            if account_results[account_id]["status"] == "error":
                failed_accounts.append({"account_id": account_id, "error": account_results[account_id].get("error", "see account_results")})

        succeeded = len(target_accounts) - len(failed_accounts)
        result: Dict[str, Any] = {
            "status": "success" if not failed_accounts else ("partial" if succeeded else "error"),
            "operation": operation,
            "dry_run": dry_run,
            "execution_timestamp": datetime.now().isoformat(),
            "target_accounts": target_accounts,
            "account_results": account_results,
            "overall_success_rate": round(succeeded / len(target_accounts) * 100, 1),
            "failed_accounts": failed_accounts,
        }
        unattributed = [arn for arn in parameters.get("resource_arns") or [] if is_write and not _arn_account(arn)]
        if unattributed:
            result["unattributed_arns"] = {
                "arns": unattributed,
                "reason": "These ARNs carry no account ID (S3 buckets, for example), so they were not tagged",
            }
        if dry_run:
            result["note"] = (
                "Dry run: nothing was changed. A real run needs parameters[\"dry_run\"] = false "
                "and ALLOW_CROSS_ACCOUNT_WRITES=true in the environment."
            )
        if result["status"] == "error":
            result["error"] = "; ".join(f["error"] for f in failed_accounts[:3])
        return result

    except Exception as e:
        return {"status": "error", "error": f"Cross-account operation execution failed: {_short_error(e)}"}


def _security_hub_summary() -> Dict[str, Any]:
    """Active Security Hub findings of the current account/region, counted by severity."""
    import boto3

    try:
        securityhub = boto3.client("securityhub", region_name=_region())
        counts: Dict[str, int] = {}
        titles: List[str] = []
        filters = {"RecordState": [{"Value": "ACTIVE", "Comparison": "EQUALS"}]}
        for page in securityhub.get_paginator("get_findings").paginate(Filters=filters, PaginationConfig={"MaxItems": 500}):
            for finding in page.get("Findings", []):
                severity = finding.get("Severity", {}).get("Label", "UNKNOWN")
                counts[severity] = counts.get(severity, 0) + 1
                if severity in ("CRITICAL", "HIGH") and len(titles) < 10:
                    titles.append(finding.get("Title", ""))
        return {"findings_by_severity": counts, "total_findings": sum(counts.values()), "top_findings": titles}
    except Exception as e:
        return {"error": f"Security Hub not available: {str(e).splitlines()[0][:200]}"}


def _config_compliance_summary() -> Dict[str, Any]:
    """AWS Config rule compliance of the current account/region."""
    import boto3

    try:
        config = boto3.client("config", region_name=_region())
        rules = config.describe_compliance_by_config_rule().get("ComplianceByConfigRules", [])
        by_status: Dict[str, int] = {}
        non_compliant = []
        for rule in rules:
            status = rule.get("Compliance", {}).get("ComplianceType", "UNKNOWN")
            by_status[status] = by_status.get(status, 0) + 1
            if status == "NON_COMPLIANT":
                non_compliant.append(rule.get("ConfigRuleName"))
        return {"rules_evaluated": len(rules), "rules_by_status": by_status, "non_compliant_rules": non_compliant}
    except Exception as e:
        return {"error": f"AWS Config not available: {str(e).splitlines()[0][:200]}"}


def _resource_inventory() -> Dict[str, Any]:
    """Resource counts of the current account/region (EC2, EBS, RDS, S3, Lambda)."""
    import boto3

    region = _region()
    inventory: Dict[str, Any] = {"region": region}
    counters = {
        "ec2_instances": lambda: sum(
            len(r["Instances"]) for r in boto3.client("ec2", region_name=region).describe_instances()["Reservations"]),
        "ebs_volumes": lambda: len(boto3.client("ec2", region_name=region).describe_volumes()["Volumes"]),
        "rds_instances": lambda: len(boto3.client("rds", region_name=region).describe_db_instances()["DBInstances"]),
        "s3_buckets": lambda: len(boto3.client("s3", region_name=region).list_buckets()["Buckets"]),
        "lambda_functions": lambda: len(boto3.client("lambda", region_name=region).list_functions()["Functions"]),
    }
    for name, count in counters.items():
        try:
            inventory[name] = count()
        except Exception as e:
            inventory[name] = f"unavailable: {e}"
    return inventory


@tool
def generate_multi_account_report(report_type: str, account_scope: str = "organization", include_costs: bool = True) -> Dict[str, Any]:
    """
    Generate a multi-account report from live AWS data.

    Accounts come from AWS Organizations and costs from Cost Explorer (both
    organization-wide). Security, compliance and inventory details are read with
    the current credentials, so they cover the current account and region only.

    Args:
        report_type: Type of report (security, cost, compliance, inventory)
        account_scope: Scope of accounts (organization)
        include_costs: Whether to include cost analysis

    Returns:
        Dict containing the multi-account report
    """
    try:
        report_kind = report_type.lower()
        if report_kind not in ("security", "cost", "compliance", "inventory"):
            return {"status": "error", "error": f"Unsupported report type: {report_type}"}

        organization = _list_organization_accounts()
        report: Dict[str, Any] = {
            "status": "success",
            "report_type": report_type,
            "account_scope": account_scope,
            "report_timestamp": datetime.now().isoformat(),
            "report_period": "30 days",
            "data_source": f"{organization['source']}, Cost Explorer, Security Hub, AWS Config (live API calls)",
            "limitations": (
                "Security, compliance and inventory sections cover the current account and region. "
                "Other accounts need a cross-account role."
            ),
            "executive_summary": {
                "organization_id": organization.get("organization_id"),
                "accounts_assessed": len(organization["accounts"]),
            },
            "account_details": {account["id"]: account for account in organization["accounts"]},
            "findings_and_recommendations": {},
            "cost_analysis": None,
            "compliance_status": {},
            "next_actions": [],
        }

        if include_costs or report_kind == "cost":
            costs = get_organization_costs(time_period_days=30)
            if costs.get("status") == "success":
                report["cost_analysis"] = costs["organization_costs"]
                report["executive_summary"]["total_cost_last_30_days"] = costs["organization_costs"]["total_organization_cost"]
                if costs.get("warning"):
                    report["cost_analysis"]["warning"] = costs["warning"]
            else:
                report["cost_analysis"] = {"error": costs.get("error")}

        if report_kind == "security":
            summary = _security_hub_summary()
            report["findings_and_recommendations"] = summary
            report["executive_summary"]["security_findings"] = summary.get("total_findings", summary.get("error"))
        elif report_kind == "compliance":
            summary = _config_compliance_summary()
            report["compliance_status"] = summary
            report["executive_summary"]["config_rules_evaluated"] = summary.get("rules_evaluated", summary.get("error"))
        elif report_kind == "inventory":
            report["resource_inventory"] = _resource_inventory()

        return report

    except Exception as e:
        return {"status": "error", "error": f"Multi-account report generation failed: {str(e)}"}


@tool
def monitor_cross_account_compliance(compliance_framework: str, monitoring_scope: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Run the automated compliance checks (SOC2, HIPAA, PCI-DSS, ISO27001) in several
    accounts and regions with live AWS API calls, and aggregate the result.

    Args:
        compliance_framework: Framework to check (SOC2, HIPAA, PCI-DSS, ISO27001)
        monitoring_scope: {"accounts": [...], "regions": [...]}. Defaults: the current
            account plus those in CROSS_ACCOUNT_ROLES, and the configured region

    Returns:
        Dict containing the compliance status per account and the violations found
    """
    try:
        from ..aws_compliance.security import check_compliance_standards, using_session

        monitoring_scope = monitoring_scope or {}
        current_account = _current_account_id()
        target_accounts = monitoring_scope.get("accounts") or _default_account_ids()
        target_regions = monitoring_scope.get("regions") or [_region()]

        compliance_status: Dict[str, Any] = {}
        violations: List[Dict[str, Any]] = []
        errors: List[Dict[str, str]] = []
        scores: List[float] = []

        for account_id in target_accounts:
            try:
                session = _session_for_account(account_id, current_account)
            except Exception as e:
                errors.append({"account_id": account_id, "error": _short_error(e)})
                continue

            regions_result: Dict[str, Any] = {}
            for region in target_regions:
                with using_session(session):
                    assessment = check_compliance_standards(compliance_framework, None, region)
                if assessment.get("status") != "success":
                    if "Unsupported compliance standard" in assessment.get("error", ""):
                        return assessment
                    errors.append({"account_id": account_id, "region": region, "error": assessment.get("error", "check failed")})
                    continue
                scores.append(assessment["overall_compliance_score"])
                regions_result[region] = {
                    "compliance_score": assessment["overall_compliance_score"],
                    "compliant_controls": assessment["compliant_controls"],
                    "non_compliant_controls": assessment["non_compliant_controls"],
                    "not_evaluated_controls": assessment["not_evaluated_controls"],
                }
                for check in assessment["compliance_checks"]:
                    if check["status"] != "non_compliant":
                        continue
                    violations.append({
                        "account_id": account_id,
                        "region": region,
                        "control": check["control"],
                        "description": check["description"],
                        "findings": check["findings"],
                        "total_findings": check.get("total_findings", len(check["findings"])),
                        "remediation": check["remediation_actions"],
                    })
            if regions_result:
                compliance_status[account_id] = regions_result

        if not scores:
            return {
                "status": "error",
                "error": "No account could be assessed: " + "; ".join(e["error"] for e in errors[:3]),
                "errors": errors,
            }

        by_control: Dict[str, Dict[str, Any]] = {}
        for violation in violations:
            entry = by_control.setdefault(violation["description"], {
                "control": violation["control"],
                "violation_type": violation["description"],
                "affected_accounts": set(),
                "recommended_action": "; ".join(violation["remediation"]),
            })
            entry["affected_accounts"].add(violation["account_id"])
        recommendations = [
            {**entry, "affected_accounts": sorted(entry["affected_accounts"])}
            for entry in sorted(by_control.values(), key=lambda item: -len(item["affected_accounts"]))
        ]

        return {
            "status": "partial" if errors else "success",
            "data_source": "Live AWS API checks (EC2, S3, RDS, CloudTrail, IAM)",
            "scope_note": "Technical subset of the standard: evidence for an audit, not a certification",
            "compliance_framework": compliance_framework.upper(),
            "monitoring_timestamp": datetime.now().isoformat(),
            "accounts_assessed": len(compliance_status),
            "regions": target_regions,
            "overall_compliance_score": round(sum(scores) / len(scores), 1),
            "compliance_status": compliance_status,
            "violations": violations,
            "remediation_recommendations": recommendations,
            "errors": errors,
        }

    except Exception as e:
        return {"status": "error", "error": f"Cross-account compliance monitoring failed: {_short_error(e)}"}
