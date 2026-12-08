"""
AWS Compliance and Security Validation Tools
Security policies, compliance standards, and vulnerability scanning
"""

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Dict, Iterator, List, Any, Optional
from datetime import datetime, timedelta
from strands import tool


@tool
def validate_security_policies(resource_type: str, configuration: Dict[str, Any], region: str = "us-east-1") -> Dict[str, Any]:
    """
    Validate AWS resource configurations against security policies
    
    Args:
        resource_type: Type of AWS resource (EC2, RDS, S3, etc.)
        configuration: Resource configuration to validate
        region: AWS region
    
    Returns:
        Dict containing security policy validation results
    """
    try:
        validation_results = {
            "status": "success",
            "resource_type": resource_type,
            "region": region,
            "validation_timestamp": datetime.now().isoformat(),
            "data_source": "Security Policy Validation (Static Analysis - Mock Data)",
            "security_findings": [],
            "compliance_status": "unknown",
            "severity_summary": {"critical": 0, "high": 0, "medium": 0, "low": 0},
            "recommendations": []
        }
        
        # Validate based on resource type
        if resource_type.upper() == "EC2":
            findings = _validate_ec2_security_policies(configuration)
            validation_results["security_findings"].extend(findings)
        elif resource_type.upper() == "S3":
            findings = _validate_s3_security_policies(configuration)
            validation_results["security_findings"].extend(findings)
        elif resource_type.upper() == "RDS":
            findings = _validate_rds_security_policies(configuration)
            validation_results["security_findings"].extend(findings)
        elif resource_type.upper() == "LAMBDA":
            findings = _validate_lambda_security_policies(configuration)
            validation_results["security_findings"].extend(findings)
        else:
            findings = _validate_generic_security_policies(configuration)
            validation_results["security_findings"].extend(findings)
        
        # Calculate severity summary
        for finding in validation_results["security_findings"]:
            severity = finding.get("severity", "low")
            validation_results["severity_summary"][severity] += 1
        
        # Determine overall compliance status
        critical_count = validation_results["severity_summary"]["critical"]
        high_count = validation_results["severity_summary"]["high"]
        
        if critical_count > 0:
            validation_results["compliance_status"] = "non_compliant"
        elif high_count > 0:
            validation_results["compliance_status"] = "partially_compliant"
        else:
            validation_results["compliance_status"] = "compliant"
        
        # Generate recommendations
        validation_results["recommendations"] = _generate_security_recommendations(
            validation_results["security_findings"]
        )
        
        return validation_results
        
    except Exception as e:
        return {"status": "error", "error": f"Security policy validation failed: {str(e)}"}


@tool
def check_compliance_standards(standard: str, resource_configurations: List[Dict[str, Any]] = None, region: str = "us-east-1") -> Dict[str, Any]:
    """
    Check the AWS account against technical controls of an industry standard
    (SOC2, HIPAA, PCI-DSS, ISO27001) using live AWS API calls: security groups,
    S3 exposure and transport policies, EBS/RDS encryption, CloudTrail and IAM MFA.

    It covers a technical subset of each standard. It is evidence for an audit,
    not a certification.

    Args:
        standard: Compliance standard (SOC2, HIPAA, PCI-DSS, ISO27001)
        resource_configurations: Optional context from the caller; the checks read the live account
        region: AWS region to inspect

    Returns:
        Dict containing compliance check results
    """
    try:
        resource_configurations = resource_configurations or []
        compliance_results = {
            "status": "success",
            "compliance_standard": standard.upper(),
            "region": region,
            "assessment_timestamp": datetime.now().isoformat(),
            "data_source": "Live AWS API checks (EC2, S3, RDS, CloudTrail, IAM)",
            "scope_note": "Technical subset of the standard: evidence for an audit, not a certification",
            "total_resources_checked": len(resource_configurations),
            "compliance_checks": [],
            "overall_compliance_score": 0,
            "compliant_controls": 0,
            "non_compliant_controls": 0,
            "not_evaluated_controls": 0,
            "remediation_actions": []
        }

        # Get compliance checks for the specific standard
        checks_by_standard = {
            "SOC2": _get_soc2_compliance_checks,
            "HIPAA": _get_hipaa_compliance_checks,
            "PCI-DSS": _get_pci_dss_compliance_checks,
            "PCIDSS": _get_pci_dss_compliance_checks,
            "PCI": _get_pci_dss_compliance_checks,
            "ISO27001": _get_iso27001_compliance_checks,
            "ISO-27001": _get_iso27001_compliance_checks,
        }
        get_checks = checks_by_standard.get(standard.upper().replace(" ", ""))
        if get_checks is None:
            return {"status": "error", "error": f"Unsupported compliance standard: {standard}"}
        checks = get_checks()

        # Run compliance checks (each check type hits AWS once, results are shared)
        cache: Dict[str, Dict[str, Any]] = {}
        for check in checks:
            check_result = _run_compliance_check(check, resource_configurations, region, cache)
            compliance_results["compliance_checks"].append(check_result)

            if check_result["status"] == "compliant":
                compliance_results["compliant_controls"] += 1
            elif check_result["status"] == "non_compliant":
                compliance_results["non_compliant_controls"] += 1
                for action in check_result.get("remediation_actions", []):
                    if action not in compliance_results["remediation_actions"]:
                        compliance_results["remediation_actions"].append(action)
            else:
                compliance_results["not_evaluated_controls"] += 1

        # Score over the controls that could be evaluated
        evaluated = compliance_results["compliant_controls"] + compliance_results["non_compliant_controls"]
        if evaluated > 0:
            compliance_results["overall_compliance_score"] = round(
                (compliance_results["compliant_controls"] / evaluated) * 100, 1
            )
        else:
            compliance_results["status"] = "error"
            compliance_results["error"] = "No control could be evaluated: check AWS credentials and permissions"

        return compliance_results

    except Exception as e:
        return {"status": "error", "error": f"Compliance standards check failed: {str(e)}"}


@tool
def generate_compliance_report(standard: str, assessment_results: Dict[str, Any], format: str = "json") -> Dict[str, Any]:
    """
    Generate comprehensive compliance report
    
    Args:
        standard: Compliance standard
        assessment_results: Results from compliance assessment
        format: Report format (json, pdf, excel)
    
    Returns:
        Dict containing the compliance report
    """
    try:
        report = {
            "status": "success",
            "report_metadata": {
                "standard": standard.upper(),
                "report_generated": datetime.now().isoformat(),
                "report_format": format,
                "assessment_period": "Current state",
                "report_version": "1.0"
            },
            "data_source": "Compliance Report Generation (Mock Data - Real AWS integration needed)",
            "executive_summary": {},
            "detailed_findings": {},
            "remediation_plan": {},
            "appendices": {}
        }
        
        # Generate executive summary
        if "overall_compliance_score" in assessment_results:
            score = assessment_results["overall_compliance_score"]
            report["executive_summary"] = {
                "compliance_score": f"{score}%",
                "compliance_level": _get_compliance_level(score),
                "total_controls_assessed": assessment_results.get("compliant_controls", 0) + assessment_results.get("non_compliant_controls", 0),
                "compliant_controls": assessment_results.get("compliant_controls", 0),
                "non_compliant_controls": assessment_results.get("non_compliant_controls", 0),
                "key_findings": _generate_key_findings(assessment_results),
                "recommended_actions": assessment_results.get("remediation_actions", [])[:5]  # Top 5 actions
            }
        
        # Generate detailed findings
        report["detailed_findings"] = {
            "compliance_checks": assessment_results.get("compliance_checks", []),
            "risk_assessment": _assess_compliance_risks(assessment_results),
            "gap_analysis": _perform_gap_analysis(assessment_results)
        }
        
        # Generate remediation plan
        report["remediation_plan"] = _generate_remediation_plan(assessment_results)
        
        # Generate appendices
        report["appendices"] = {
            "compliance_framework_reference": _get_framework_reference(standard),
            "technical_configurations": _extract_technical_configurations(assessment_results),
            "definitions_and_acronyms": _get_definitions_and_acronyms(standard)
        }
        
        return report
        
    except Exception as e:
        return {"status": "error", "error": f"Compliance report generation failed: {str(e)}"}


@tool
def scan_security_vulnerabilities(resource_type: str, scan_scope: str = "configuration", region: str = "us-east-1") -> Dict[str, Any]:
    """
    Scan for security vulnerabilities in AWS resources
    
    Args:
        resource_type: Type of AWS resource to scan
        scan_scope: Scope of scan (configuration, network, data, all)
        region: AWS region
    
    Returns:
        Dict containing vulnerability scan results
    """
    try:
        scan_results = {
            "status": "success",
            "resource_type": resource_type,
            "scan_scope": scan_scope,
            "region": region,
            "scan_timestamp": datetime.now().isoformat(),
            "data_source": "Security Vulnerability Scan (Mock Data - Real AWS Inspector/Security Hub integration needed)",
            "vulnerabilities": [],
            "vulnerability_summary": {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0},
            "remediation_priority": [],
            "compliance_impact": []
        }
        
        # Perform vulnerability scans based on resource type and scope
        if scan_scope == "configuration" or scan_scope == "all":
            config_vulns = _scan_configuration_vulnerabilities(resource_type)
            scan_results["vulnerabilities"].extend(config_vulns)
        
        if scan_scope == "network" or scan_scope == "all":
            network_vulns = _scan_network_vulnerabilities(resource_type)
            scan_results["vulnerabilities"].extend(network_vulns)
        
        if scan_scope == "data" or scan_scope == "all":
            data_vulns = _scan_data_vulnerabilities(resource_type)
            scan_results["vulnerabilities"].extend(data_vulns)
        
        # Calculate vulnerability summary
        for vuln in scan_results["vulnerabilities"]:
            severity = vuln.get("severity", "info")
            scan_results["vulnerability_summary"][severity] += 1
        
        # Prioritize remediation
        scan_results["remediation_priority"] = _prioritize_remediation(scan_results["vulnerabilities"])
        
        # Assess compliance impact
        scan_results["compliance_impact"] = _assess_compliance_impact(scan_results["vulnerabilities"])
        
        return scan_results
        
    except Exception as e:
        return {"status": "error", "error": f"Security vulnerability scan failed: {str(e)}"}


# Helper functions for security policy validation
def _validate_ec2_security_policies(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Validate EC2 security policies"""
    findings = []
    
    # Check for public instances
    if config.get("associate_public_ip_address"):
        findings.append({
            "policy": "EC2-PUBLIC-ACCESS",
            "severity": "high",
            "finding": "EC2 instance has public IP address",
            "recommendation": "Use private instances with NAT Gateway or ALB",
            "cis_control": "CIS 4.1"
        })
    
    # Check security groups
    security_groups = config.get("security_groups", [])
    for sg in security_groups:
        if "0.0.0.0/0" in str(sg):
            findings.append({
                "policy": "EC2-SG-OPEN-TO-WORLD",
                "severity": "critical",
                "finding": "Security group allows access from 0.0.0.0/0",
                "recommendation": "Restrict source IP ranges to minimum required",
                "cis_control": "CIS 4.2"
            })
    
    return findings


def _validate_s3_security_policies(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Validate S3 security policies"""
    findings = []
    
    # Check public access
    if config.get("public_read_access") or config.get("public_write_access"):
        findings.append({
            "policy": "S3-PUBLIC-ACCESS",
            "severity": "critical",
            "finding": "S3 bucket allows public access",
            "recommendation": "Disable public access and use bucket policies",
            "cis_control": "CIS 2.1.1"
        })
    
    # Check encryption
    if not config.get("server_side_encryption"):
        findings.append({
            "policy": "S3-ENCRYPTION-DISABLED",
            "severity": "high",
            "finding": "S3 bucket encryption not enabled",
            "recommendation": "Enable AES-256 or KMS encryption",
            "cis_control": "CIS 2.1.2"
        })
    
    return findings


def _validate_rds_security_policies(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Validate RDS security policies"""
    findings = []
    
    # Check encryption
    if not config.get("encrypted"):
        findings.append({
            "policy": "RDS-ENCRYPTION-DISABLED",
            "severity": "high",
            "finding": "RDS instance encryption not enabled",
            "recommendation": "Enable encryption at rest",
            "cis_control": "CIS 2.3.1"
        })
    
    # Check public accessibility
    if config.get("publicly_accessible"):
        findings.append({
            "policy": "RDS-PUBLIC-ACCESS",
            "severity": "critical",
            "finding": "RDS instance is publicly accessible",
            "recommendation": "Disable public access and use private subnets",
            "cis_control": "CIS 2.3.2"
        })
    
    return findings


def _validate_lambda_security_policies(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Validate Lambda security policies"""
    findings = []
    
    # Check environment variables encryption
    if config.get("environment_variables") and not config.get("kms_key_arn"):
        findings.append({
            "policy": "LAMBDA-ENV-ENCRYPTION",
            "severity": "medium",
            "finding": "Lambda environment variables not encrypted with KMS",
            "recommendation": "Use KMS key to encrypt environment variables",
            "cis_control": "CIS 3.1"
        })
    
    return findings


def _validate_generic_security_policies(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Validate generic security policies"""
    findings = []
    
    # Check for missing tags
    if not config.get("tags"):
        findings.append({
            "policy": "RESOURCE-TAGGING",
            "severity": "low",
            "finding": "Resource missing required tags",
            "recommendation": "Add tags for compliance and cost management",
            "cis_control": "General"
        })
    
    return findings


# Helper functions for compliance standards
def _control(control: str, description: str, check_type: str) -> Dict[str, Any]:
    return {"control": control, "description": description, "check_type": check_type}


def _get_soc2_compliance_checks() -> List[Dict[str, Any]]:
    """SOC 2 (Trust Services Criteria) controls with an automated check"""
    return [
        _control("CC6.1", "Logical access - network access restricted to authorized sources", "network_security"),
        _control("CC6.1", "Logical access - data at rest is encrypted", "encryption_at_rest"),
        _control("CC6.2", "Access management - multi-factor authentication for users", "access_controls"),
        _control("CC6.6", "Boundary protection - storage is not publicly accessible", "public_storage"),
        _control("CC6.7", "Data transmission - data in transit is protected", "encryption_in_transit"),
        _control("CC7.2", "Monitoring - API activity is logged", "audit_logging"),
    ]


def _get_hipaa_compliance_checks() -> List[Dict[str, Any]]:
    """HIPAA Security Rule technical safeguards with an automated check"""
    return [
        _control("164.312(a)(1)", "Access control - unique user identification and MFA", "access_controls"),
        _control("164.312(a)(2)(iv)", "Encryption and decryption of data at rest", "encryption_at_rest"),
        _control("164.312(b)", "Audit controls - activity is recorded", "audit_logging"),
        _control("164.312(e)(1)", "Transmission security", "encryption_in_transit"),
        _control("164.308(a)(4)", "Information access management - no public data stores", "public_storage"),
    ]


def _get_pci_dss_compliance_checks() -> List[Dict[str, Any]]:
    """PCI DSS requirements with an automated check"""
    return [
        _control("PCI-DSS 1", "Network security controls restrict inbound traffic", "network_security"),
        _control("PCI-DSS 3", "Stored account data is protected (encryption at rest)", "encryption_at_rest"),
        _control("PCI-DSS 4", "Data is protected in transit over open networks", "encryption_in_transit"),
        _control("PCI-DSS 8", "Users are authenticated with MFA", "access_controls"),
        _control("PCI-DSS 10", "Access to system components is logged", "audit_logging"),
    ]


def _get_iso27001_compliance_checks() -> List[Dict[str, Any]]:
    """ISO/IEC 27001 Annex A controls with an automated check"""
    return [
        _control("A.9.4.2", "Secure log-on procedures (MFA)", "access_controls"),
        _control("A.10.1.1", "Cryptographic controls - data at rest", "encryption_at_rest"),
        _control("A.12.4.1", "Event logging", "audit_logging"),
        _control("A.13.1.1", "Network controls", "network_security"),
        _control("A.13.2.1", "Information transfer - data in transit", "encryption_in_transit"),
    ]


_ADMIN_AND_DB_PORTS = {22: "SSH", 3389: "RDP", 3306: "MySQL", 5432: "PostgreSQL", 1433: "SQL Server", 6379: "Redis", 27017: "MongoDB"}


# boto3 session used by the evaluators. None means the default credentials; the
# multi-account tools set an assumed-role session to check another account.
_session_var: ContextVar[Optional[Any]] = ContextVar("compliance_session", default=None)


@contextmanager
def using_session(session: Optional[Any]) -> Iterator[None]:
    """Run the compliance evaluators with the given boto3 session."""
    token = _session_var.set(session)
    try:
        yield
    finally:
        _session_var.reset(token)


def _aws_client(service: str, region_name: str) -> Any:
    import boto3

    return (_session_var.get() or boto3).client(service, region_name=region_name)


def _evaluate_network_security(region: str) -> Dict[str, Any]:
    """Security groups that expose admin or database ports (or everything) to the internet."""
    findings = []
    ec2 = _aws_client("ec2", region_name=region)
    for page in ec2.get_paginator("describe_security_groups").paginate():
        for group in page.get("SecurityGroups", []):
            for rule in group.get("IpPermissions", []):
                open_to_world = any(r.get("CidrIp") == "0.0.0.0/0" for r in rule.get("IpRanges", [])) or \
                    any(r.get("CidrIpv6") == "::/0" for r in rule.get("Ipv6Ranges", []))
                if not open_to_world:
                    continue
                from_port, to_port = rule.get("FromPort"), rule.get("ToPort")
                if rule.get("IpProtocol") == "-1" or from_port is None:
                    exposed = ["all traffic"]
                else:
                    exposed = [f"{name} ({port})" for port, name in _ADMIN_AND_DB_PORTS.items() if from_port <= port <= to_port]
                if exposed:
                    findings.append(f"{group['GroupId']} ({group.get('GroupName', '')}) exposes {', '.join(exposed)} to 0.0.0.0/0")
    return {"findings": findings, "remediation": "Restrict security group ingress on admin and database ports to known CIDR ranges"}


def _evaluate_encryption_at_rest(region: str) -> Dict[str, Any]:
    """Unencrypted EBS volumes and RDS instances."""
    findings = []
    ec2 = _aws_client("ec2", region_name=region)
    for page in ec2.get_paginator("describe_volumes").paginate():
        findings.extend(f"EBS volume {v['VolumeId']} is not encrypted" for v in page.get("Volumes", []) if not v.get("Encrypted"))
    try:
        rds = _aws_client("rds", region_name=region)
        for page in rds.get_paginator("describe_db_instances").paginate():
            findings.extend(
                f"RDS instance {db['DBInstanceIdentifier']} is not encrypted"
                for db in page.get("DBInstances", []) if not db.get("StorageEncrypted")
            )
    except Exception:
        pass  # RDS not reachable: the EBS result still stands
    return {"findings": findings, "remediation": "Enable EBS encryption by default and encrypt existing volumes and databases"}


def _bucket_policies(region: str) -> List[Dict[str, Any]]:
    """Bucket name + parsed bucket policy (None when the bucket has no policy)."""
    from botocore.exceptions import ClientError

    s3 = _aws_client("s3", region_name=region)
    buckets = []
    for bucket in s3.list_buckets().get("Buckets", []):
        try:
            policy = json.loads(s3.get_bucket_policy(Bucket=bucket["Name"])["Policy"])
        except ClientError:
            policy = None
        buckets.append({"name": bucket["Name"], "policy": policy})
    return buckets


def _statements(policy: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    statements = (policy or {}).get("Statement", [])
    return statements if isinstance(statements, list) else [statements]


def _evaluate_public_storage(region: str) -> Dict[str, Any]:
    """S3 buckets whose policy grants access to everyone."""
    findings = []
    for bucket in _bucket_policies(region):
        for statement in _statements(bucket["policy"]):
            principal = statement.get("Principal")
            is_public = principal == "*" or (isinstance(principal, dict) and principal.get("AWS") == "*")
            if statement.get("Effect") == "Allow" and is_public and not statement.get("Condition"):
                findings.append(f"S3 bucket {bucket['name']} has a public bucket policy")
                break
    return {"findings": findings, "remediation": "Remove public bucket policies and enable S3 Block Public Access"}


def _evaluate_encryption_in_transit(region: str) -> Dict[str, Any]:
    """S3 buckets that do not deny requests made without TLS."""
    findings = []
    for bucket in _bucket_policies(region):
        enforces_tls = any(
            statement.get("Effect") == "Deny"
            and str(statement.get("Condition", {}).get("Bool", {}).get("aws:SecureTransport", "")).lower() == "false"
            for statement in _statements(bucket["policy"])
        )
        if not enforces_tls:
            findings.append(f"S3 bucket {bucket['name']} does not enforce TLS (no aws:SecureTransport deny)")
    return {"findings": findings, "remediation": "Add a bucket policy that denies requests when aws:SecureTransport is false"}


def _evaluate_audit_logging(region: str) -> Dict[str, Any]:
    """CloudTrail must have at least one trail that is logging."""
    cloudtrail = _aws_client("cloudtrail", region_name=region)
    trails = cloudtrail.describe_trails().get("trailList", [])
    logging_trails = []
    for trail in trails:
        try:
            if cloudtrail.get_trail_status(Name=trail.get("TrailARN") or trail["Name"]).get("IsLogging"):
                logging_trails.append(trail["Name"])
        except Exception:
            continue
    findings = [] if logging_trails else ["No CloudTrail trail is logging API activity in this region"]
    return {"findings": findings, "remediation": "Create a multi-region CloudTrail trail that delivers to a protected S3 bucket"}


def _evaluate_access_controls(region: str) -> Dict[str, Any]:
    """Root MFA and MFA for IAM users."""
    iam = _aws_client("iam", region_name=region)
    findings = []
    if not iam.get_account_summary().get("SummaryMap", {}).get("AccountMFAEnabled"):
        findings.append("The root user has no MFA device")
    for page in iam.get_paginator("list_users").paginate():
        for user in page.get("Users", []):
            if not iam.list_mfa_devices(UserName=user["UserName"]).get("MFADevices"):
                findings.append(f"IAM user {user['UserName']} has no MFA device")
    return {"findings": findings, "remediation": "Enable MFA for the root user and every IAM user (or move users to IAM Identity Center)"}


_COMPLIANCE_EVALUATORS = {
    "network_security": _evaluate_network_security,
    "security_groups": _evaluate_network_security,
    "encryption_at_rest": _evaluate_encryption_at_rest,
    "public_storage": _evaluate_public_storage,
    "encryption_in_transit": _evaluate_encryption_in_transit,
    "audit_logging": _evaluate_audit_logging,
    "access_controls": _evaluate_access_controls,
}


def _run_compliance_check(check: Dict[str, Any], configurations: List[Dict[str, Any]],
                          region: str = "us-east-1", cache: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Evaluate one control against the live account. Status: compliant, non_compliant or not_evaluated."""
    result = {
        "control": check["control"],
        "description": check["description"],
        "check_type": check["check_type"],
        "findings": [],
        "remediation_actions": [],
    }
    evaluator = _COMPLIANCE_EVALUATORS.get(check["check_type"])
    if evaluator is None:
        return {**result, "status": "not_evaluated", "reason": "No automated check for this control"}

    cache = cache if cache is not None else {}
    if check["check_type"] not in cache:
        try:
            cache[check["check_type"]] = evaluator(region)
        except Exception as e:
            cache[check["check_type"]] = {"error": str(e).splitlines()[0][:200] if str(e) else type(e).__name__}
    evaluation = cache[check["check_type"]]

    if "error" in evaluation:
        return {**result, "status": "not_evaluated", "reason": f"AWS API call failed: {evaluation['error']}"}
    if evaluation["findings"]:
        return {
            **result,
            "status": "non_compliant",
            "findings": evaluation["findings"][:25],
            "total_findings": len(evaluation["findings"]),
            "remediation_actions": [evaluation["remediation"]],
        }
    return {**result, "status": "compliant"}


def _generate_security_recommendations(findings: List[Dict[str, Any]]) -> List[str]:
    """Generate security recommendations based on findings"""
    recommendations = []
    
    critical_findings = [f for f in findings if f.get("severity") == "critical"]
    if critical_findings:
        recommendations.append("Address all critical security findings immediately")
    
    recommendations.extend([
        "Implement regular security assessments",
        "Enable CloudTrail for audit logging",
        "Use AWS Config for compliance monitoring",
        "Implement least privilege access principles"
    ])
    
    return recommendations[:10]  # Return top 10 recommendations


def _get_compliance_level(score: float) -> str:
    """Determine compliance level based on score"""
    if score >= 95:
        return "Excellent"
    elif score >= 85:
        return "Good"
    elif score >= 70:
        return "Satisfactory"
    elif score >= 50:
        return "Needs Improvement"
    else:
        return "Poor"


def _generate_key_findings(assessment_results: Dict[str, Any]) -> List[str]:
    """Generate key findings from assessment results"""
    findings = []
    
    non_compliant = assessment_results.get("non_compliant_controls", 0)
    if non_compliant > 0:
        findings.append(f"{non_compliant} non-compliant controls identified")
    
    findings.extend([
        "Regular security assessments recommended",
        "Implementation of automated compliance monitoring suggested"
    ])
    
    return findings[:5]


def _assess_compliance_risks(assessment_results: Dict[str, Any]) -> Dict[str, Any]:
    """Assess risks based on compliance results"""
    return {
        "overall_risk_level": "Medium",
        "key_risk_areas": ["Network Security", "Data Protection"],
        "risk_mitigation_priority": ["Critical findings first", "High findings second"]
    }


def _perform_gap_analysis(assessment_results: Dict[str, Any]) -> Dict[str, Any]:
    """Perform gap analysis"""
    return {
        "identified_gaps": ["Security policy documentation", "Automated monitoring"],
        "gap_priority": ["High", "Medium"],
        "recommended_timeline": "3-6 months for full compliance"
    }


def _generate_remediation_plan(assessment_results: Dict[str, Any]) -> Dict[str, Any]:
    """Generate remediation plan"""
    return {
        "immediate_actions": assessment_results.get("remediation_actions", [])[:3],
        "short_term_actions": ["Implement automated monitoring", "Update security policies"],
        "long_term_actions": ["Regular compliance assessments", "Security awareness training"],
        "estimated_timeline": "3-6 months",
        "required_resources": ["Security team", "Cloud architects", "Compliance officer"]
    }


def _get_framework_reference(standard: str) -> Dict[str, Any]:
    """Get compliance framework reference"""
    return {
        "framework_name": standard,
        "version": "Latest",
        "reference_url": f"https://example.com/{standard.lower()}-framework",
        "key_principles": ["Confidentiality", "Integrity", "Availability"]
    }


def _extract_technical_configurations(assessment_results: Dict[str, Any]) -> Dict[str, Any]:
    """Extract technical configurations from assessment"""
    return {
        "assessed_resources": assessment_results.get("total_resources_checked", 0),
        "configuration_details": "Available upon request",
        "technical_standards": "AWS best practices applied"
    }


def _get_definitions_and_acronyms(standard: str) -> Dict[str, str]:
    """Get definitions and acronyms for the standard"""
    return {
        "AWS": "Amazon Web Services",
        "IAM": "Identity and Access Management",
        "VPC": "Virtual Private Cloud",
        "KMS": "Key Management Service"
    }


def _scan_configuration_vulnerabilities(resource_type: str) -> List[Dict[str, Any]]:
    """Scan for configuration vulnerabilities"""
    vulnerabilities = []
    
    if resource_type.upper() == "EC2":
        vulnerabilities.append({
            "vulnerability_id": "CONFIG-001",
            "severity": "high",
            "title": "Default security group allows all traffic",
            "description": "Default security group has overly permissive rules",
            "remediation": "Remove or restrict default security group rules"
        })
    
    return vulnerabilities


def _scan_network_vulnerabilities(resource_type: str) -> List[Dict[str, Any]]:
    """Scan for network vulnerabilities"""
    return [
        {
            "vulnerability_id": "NET-001",
            "severity": "medium",
            "title": "Network segmentation insufficient",
            "description": "Resources not properly segmented by network",
            "remediation": "Implement proper VPC and subnet design"
        }
    ]


def _scan_data_vulnerabilities(resource_type: str) -> List[Dict[str, Any]]:
    """Scan for data vulnerabilities"""
    return [
        {
            "vulnerability_id": "DATA-001",
            "severity": "critical",
            "title": "Data encryption at rest not enabled",
            "description": "Sensitive data stored without encryption",
            "remediation": "Enable encryption at rest using AWS KMS"
        }
    ]


def _prioritize_remediation(vulnerabilities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Prioritize remediation actions"""
    # Sort by severity: critical, high, medium, low, info
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    
    sorted_vulns = sorted(vulnerabilities, key=lambda x: severity_order.get(x.get("severity", "info"), 4))
    
    return [
        {
            "priority": i + 1,
            "vulnerability_id": vuln["vulnerability_id"],
            "title": vuln["title"],
            "severity": vuln["severity"],
            "remediation": vuln["remediation"]
        }
        for i, vuln in enumerate(sorted_vulns[:10])  # Top 10 priorities
    ]


def _assess_compliance_impact(vulnerabilities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Assess compliance impact of vulnerabilities"""
    impact_assessment = []
    
    for vuln in vulnerabilities:
        if vuln.get("severity") in ["critical", "high"]:
            impact_assessment.append({
                "vulnerability_id": vuln["vulnerability_id"],
                "compliance_frameworks_affected": ["SOC2", "HIPAA", "PCI-DSS"],
                "impact_level": "High",
                "required_action": "Immediate remediation required"
            })
    
    return impact_assessment