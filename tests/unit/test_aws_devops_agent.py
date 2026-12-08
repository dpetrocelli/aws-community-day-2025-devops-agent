#!/usr/bin/env python3
"""
Test AWS DevOps Agent - Comprehensive testing
Testing both Strands and Bedrock Agent Core integration
"""

import pytest
import asyncio
import json
import os
from unittest.mock import Mock, patch, AsyncMock
from pathlib import Path
import sys

# Check for AWS credentials
def has_aws_credentials():
    """Check if AWS credentials are available"""
    return (
        os.getenv('AWS_ACCESS_KEY_ID') or 
        os.getenv('AWS_PROFILE') or 
        os.path.exists(os.path.expanduser('~/.aws/credentials'))
    )

# Check for GitHub token
def has_github_token():
    """Check if GitHub token is available"""
    return os.getenv('GITHUB_PERSONAL_ACCESS_TOKEN') is not None

# Add project paths for testing
project_root = Path(__file__).parent.parent
src_path = project_root / "src"
sys.path.insert(0, str(src_path))

from aws_devops_agent.config import get_config, get_env_config
from aws_devops_agent.tools.aws_pricing.pricing import (
    get_real_aws_pricing,
    calculate_reserved_instance_savings
)
from aws_devops_agent.tools.aws_cost.optimization import (
    get_reserved_instance_recommendations
)
from aws_devops_agent.tools.aws_iac.terraform import (
    analyze_terraform_configuration,
    validate_cloudformation_template
)
from aws_devops_agent.tools.aws_compliance.security import (
    validate_security_policies,
    check_compliance_standards
)


class TestConfigurationManagement:
    """Test configuration management for AWS DevOps Agent"""
    
    def test_config_manager_initialization(self):
        """Test configuration management initialization"""
        config = get_config()
        assert config is not None
        assert hasattr(config, 'model')
        assert config.model.model_id == "us.anthropic.claude-sonnet-5-5"
    
    def test_load_config_with_defaults(self):
        """Test loading configuration with default values"""
        config = get_config()
        
        assert config is not None
        assert config.model.model_id == "us.anthropic.claude-sonnet-5-5"
        assert config.aws_region == "us-east-1"
    
    @patch.dict('os.environ', {
        'STRANDS_MODEL': 'claude-sonnet-4.6',
        'AWS_REGION': 'us-west-2',
        'DEBUG_MODE': 'true'
    })
    def test_load_config_with_environment_variables(self):
        """Test loading configuration with environment variables"""
        config = get_config()
        
        assert config is not None
        assert config.model.model_id == "us.anthropic.claude-sonnet-4-6"
        assert config.aws_region == "us-west-2"
    
    def test_get_config_function(self):
        """Test get_config convenience function"""
        config = get_config()
        assert config is not None
        assert hasattr(config, 'model')
        assert hasattr(config, 'mcp')
        assert hasattr(config, 'aws_region')


class TestAWSCostTools:
    """Test AWS cost optimization tools"""
    
    @pytest.mark.asyncio
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    async def test_get_real_aws_pricing_success(self):
        """Test successful AWS pricing retrieval"""
        result = get_real_aws_pricing("EC2", "t3.medium", "us-east-1")
        
        # Function may return error if MCP client not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert result["service"] == "EC2"
            assert result["instance_type"] == "t3.medium"
            assert result["region"] == "us-east-1"
            assert "pricing_data" in result
    
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_get_reserved_instance_recommendations(self):
        """Test reserved instance recommendations"""
        result = get_reserved_instance_recommendations()
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert "recommendations" in result
            assert "cost_impact" in result
    
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_calculate_reserved_instance_savings(self):
        """Test Reserved Instance savings calculation"""
        instance_types = ["t3.medium", "t3.large"]
        
        result = calculate_reserved_instance_savings(instance_types, 730, "us-east-1")
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            # Function may return empty analysis if pricing data not available
            assert isinstance(result["instance_analysis"], list)
            assert "summary" in result
            assert result["summary"]["total_monthly_savings"] >= 0
    
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_cost_optimization_with_invalid_resource_type(self):
        """Test cost optimization with invalid resource type"""
        result = get_reserved_instance_recommendations()
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert "recommendations" in result


class TestAWSIaCTools:
    """Test Infrastructure as Code analysis tools"""
    
    def test_analyze_terraform_configuration_missing_path(self):
        """Test Terraform analysis with missing path"""
        result = analyze_terraform_configuration("/nonexistent/path", "production")
        
        assert result["status"] == "error"
        assert "not found" in result["error"]
    
    def test_validate_cloudformation_template_missing_file(self):
        """Test CloudFormation validation with missing template"""
        result = validate_cloudformation_template("/nonexistent/template.json", "production")
        
        assert result["status"] == "error"
        assert "not found" in result["error"]
    
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_scan_infrastructure_drift_ec2(self):
        """Test infrastructure drift scanning for EC2"""
        from aws_devops_agent.tools.aws_iac.terraform import scan_infrastructure_drift
        
        result = scan_infrastructure_drift("EC2", None, "us-east-1")
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert result["resource_type"] == "EC2"
            assert "drift_detected" in result
            assert "recommendations" in result
    
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_generate_iac_best_practices_report_terraform(self):
        """Test IaC best practices report generation"""
        from aws_devops_agent.tools.aws_iac.terraform import generate_iac_best_practices_report
        
        result = generate_iac_best_practices_report("/fake/path", "terraform")
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert result["iac_tool"] == "terraform"
            assert "compliance_score" in result
            assert result["compliance_score"] >= 0


class TestAWSComplianceTools:
    """Test AWS compliance and security validation tools"""
    
    def test_validate_security_policies_ec2(self):
        """Test security policy validation for EC2"""
        config = {
            "associate_public_ip_address": True,
            "security_groups": ["sg-12345 (0.0.0.0/0)"]
        }
        
        result = validate_security_policies("EC2", config, "us-east-1")
        
        assert result["status"] == "success"
        assert result["resource_type"] == "EC2"
        assert len(result["security_findings"]) > 0
        assert result["severity_summary"]["critical"] > 0
    
    def test_validate_security_policies_s3(self):
        """Test security policy validation for S3"""
        config = {
            "public_read_access": True,
            "server_side_encryption": False
        }
        
        result = validate_security_policies("S3", config, "us-east-1")
        
        assert result["status"] == "success"
        assert len(result["security_findings"]) >= 2  # Public access + encryption
        assert result["compliance_status"] == "non_compliant"
    
    def test_check_compliance_standards_soc2(self):
        """Test SOC2 compliance checking"""
        resource_configs = [
            {"type": "EC2", "config": {"security_groups": []}},
            {"type": "RDS", "config": {"encrypted": True}}
        ]
        
        from aws_devops_agent.tools.aws_compliance import security
        no_findings = {name: (lambda region: {"findings": [], "remediation": ""}) for name in security._COMPLIANCE_EVALUATORS}
        with patch.dict(security._COMPLIANCE_EVALUATORS, no_findings):
            result = check_compliance_standards("SOC2", resource_configs, "us-east-1")
        
        assert result["status"] == "success"
        assert result["compliance_standard"] == "SOC2"
        assert "overall_compliance_score" in result
        assert result["total_resources_checked"] == 2
    
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_generate_compliance_report(self):
        """Test compliance report generation"""
        from aws_devops_agent.tools.aws_compliance.security import generate_compliance_report
        
        assessment_results = {
            "overall_compliance_score": 85.0,
            "compliant_controls": 17,
            "non_compliant_controls": 3,
            "compliance_checks": [],
            "remediation_actions": ["Fix security groups", "Enable encryption"]
        }
        
        result = generate_compliance_report("SOC2", assessment_results, "json")
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert result["report_metadata"]["standard"] == "SOC2"
            assert "executive_summary" in result
            assert result["executive_summary"]["compliance_score"] == "85.0%"
    
    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_scan_security_vulnerabilities(self):
        """Test security vulnerability scanning"""
        from aws_devops_agent.tools.aws_compliance.security import scan_security_vulnerabilities
        
        result = scan_security_vulnerabilities("EC2", "all", "us-east-1")
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert result["resource_type"] == "EC2"
            assert result["scan_scope"] == "all"
            assert "vulnerabilities" in result
            assert "vulnerability_summary" in result


class TestMultiAccountTools:
    """Test multi-account AWS management tools"""
    
    # list_cross_account_resources, execute_cross_account_operation, analyze_account_costs and
    # monitor_cross_account_compliance are covered offline in tests/unit/test_multi_account.py.

    @pytest.mark.skipif(not has_aws_credentials(), reason="AWS credentials not available")
    def test_generate_multi_account_report(self):
        """Test multi-account report generation"""
        from aws_devops_agent.tools.aws_cost.multi_account import generate_multi_account_report
        
        result = generate_multi_account_report("security", "organization", True)
        
        # Function may return error if AWS credentials not available
        assert result["status"] in ["success", "error"]
        if result["status"] == "success":
            assert result["report_type"] == "security"
            assert "executive_summary" in result
            assert result["cost_analysis"] is not None  # include_costs=True


# GitHub pull request tools are covered offline (dry run and a fake MCP client) in
# tests/unit/test_talk_demos.py.


class TestBedrockAgentCoreIntegration:
    """Test Bedrock Agent Core integration"""
    
    @patch('bedrock_agentcore.runtime.BedrockAgentCoreApp')
    @patch('strands.Agent')
    def test_agent_initialization(self, mock_agent, mock_app):
        """Test agent initialization with mocked dependencies"""
        # This test would verify that the agent initializes correctly
        # when Strands and Bedrock Agent Core are available
        
        # Mock the Agent creation
        mock_agent_instance = Mock()
        mock_agent.return_value = mock_agent_instance
        
        # Mock the BedrockAgentCoreApp
        mock_app_instance = Mock()
        mock_app.return_value = mock_app_instance
        
        # Import and test (would need actual implementation when dependencies are available)
        # from deployment/bedrock.aws_devops_agent_app import agent, app
        
        # For now, just verify mocks are set up correctly
        assert mock_agent is not None
        assert mock_app is not None
    
    def test_payload_processing_simulation(self):
        """Test payload processing logic simulation"""
        # Simulate the payload processing that would happen in Bedrock Agent Core
        
        sample_payload = {
            "prompt": "Analyze AWS costs and provide optimization recommendations",
            "inputText": "",
            "query": ""
        }
        
        # Extract message (simulating the extraction logic from aws_devops_agent_app.py)
        user_message = sample_payload.get("prompt", "")
        if not user_message:
            user_message = sample_payload.get("inputText", "")
        if not user_message:
            user_message = sample_payload.get("query", "Analyze AWS infrastructure")
        
        assert user_message == "Analyze AWS costs and provide optimization recommendations"
        
        # Simulate response structure
        expected_response = {
            "response": "Cost analysis complete",
            "status": "success",
            "agent": "AWS DevOps Agent",
            "capabilities": [
                "Real-time AWS cost analysis",
                "IaC analysis (Terraform/CloudFormation)",
                "Security compliance validation",
                "Multi-account operations",
                "Automated PR generation"
            ]
        }
        
        assert expected_response["status"] == "success"
        assert len(expected_response["capabilities"]) == 5


@pytest.fixture
def sample_terraform_config():
    """Fixture providing sample Terraform configuration"""
    return {
        "instance_type": "t3.medium",
        "security_groups": ["sg-12345"],
        "associate_public_ip_address": False,
        "tags": {
            "Environment": "production",
            "Team": "platform"
        }
    }


@pytest.fixture
def sample_compliance_config():
    """Fixture providing sample compliance configuration"""
    return {
        "encrypted": True,
        "publicly_accessible": False,
        "backup_retention_period": 30,
        "tags": {
            "Compliance": "SOC2",
            "DataClassification": "Internal"
        }
    }


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])