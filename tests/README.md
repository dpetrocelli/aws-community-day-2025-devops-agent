# 🧪 AWS DevOps Agent - Test Suite

This directory contains the comprehensive test suite for the AWS DevOps Agent, organized by test type and functionality.

## 📁 Test Organization

| Folder | Files | Needs |
|---|---|---|
| `unit/` | `test_aws_devops_agent.py` (tools and agent), `test_local_mode.py` (Ollama provider, emulator endpoint), `test_talk_demos.py` (every demo from the talk: Terraform and CDK examples, pull request dry run, consent, compliance, organization costs) | Nothing: offline |
| `cdk/` | `test_cdk_analysis.py` | Nothing: offline |
| `terraform/` | `test_terraform_analysis.py`, `test_terraform_integration.py` | Nothing: offline |
| `security/` | `test_aws_security_analysis.py` | Nothing: offline |
| `document_generation/` | `test_document_generation.py`, `test_agent_document_generation.py` | Nothing: offline |
| `unit/test_strands_mcp.py`, `unit/test_terraform_mcp.py`, `integration/` | MCP servers, GitHub, complete workflow | Live only: AWS credentials, GitHub token, network |
| `github/run_github_mcp_integration.py` | Manual script, not collected by pytest | GitHub token |

`conftest.py` makes the default run offline: it hides AWS and GitHub credentials from
the test process and does not collect the live modules. `RUN_LIVE_TESTS=1` turns them on.

## 🧪 Running Tests

```bash
make test        # all offline tests (what CI runs)
make test-all    # offline + live, with your AWS and GitHub configuration

# Directly
python -m pytest tests/ -q
python -m pytest tests/ --cov=src/aws_devops_agent
```

### Run Specific Test Categories
```bash
# CDK tests only
python -m pytest tests/cdk/

# Document generation tests
python -m pytest tests/document_generation/

# Integration tests
python -m pytest tests/integration/

# Unit tests
python -m pytest tests/unit/
```

### Run Individual Tests
```bash
# Specific test file
python -m pytest tests/cdk/test_cdk_analysis.py

# Specific test function
python -m pytest tests/cdk/test_cdk_analysis.py::test_analyze_cdk_project
```

### Quick Testing
```bash
# Quick functionality check
python tests/quick_test.py

# Interactive testing
python tests/interactive_test.py
```

## 📊 Test Categories

### 🏗️ **CDK Tests**
- **Purpose**: Test AWS CDK project analysis and synthesis
- **Coverage**: Project analysis, synthesis, optimization, reporting
- **Dependencies**: CDK CLI (optional), Strands SDK

### 📄 **Document Generation Tests**
- **Purpose**: Test report generation and document creation
- **Coverage**: Markdown, JSON, CSV, Excel report generation
- **Dependencies**: Report generator utilities

### 🔗 **Integration Tests**
- **Purpose**: Test end-to-end workflows and external integrations
- **Coverage**: MCP servers, GitHub integration, complete workflows
- **Dependencies**: AWS credentials, MCP servers

### 🧩 **Unit Tests**
- **Purpose**: Test individual components in isolation
- **Coverage**: Core functions, utilities, client classes
- **Dependencies**: Minimal external dependencies

## 🔧 Test Configuration

### Environment Setup
```bash
# Activate virtual environment
source .venv/bin/activate

# Install test dependencies
pip install -r requirements_dev.txt

# Set up test environment
export AWS_REGION=us-east-1
export LOG_LEVEL=INFO
```

### Test Data
- **Example projects**: `examples/terraform-demo` and `examples/cdk-demo`
- **Mock Data**: Generated during test execution
- **Sample Projects**: Created for CDK testing

## 📈 Test Coverage

### Current Coverage Areas
- ✅ **CDK Analysis**: Project synthesis, analysis, optimization
- ✅ **Document Generation**: Report creation, formatting, organization
- ✅ **MCP Integration**: AWS MCP servers, GitHub integration
- ✅ **Agent Core**: Main agent functionality, tool integration
- ✅ **Safety Features**: Consent requirements, safety checks

### Coverage Goals
- 🎯 **90%+ Code Coverage**: Comprehensive test coverage
- 🎯 **All Critical Paths**: Test all major workflows
- 🎯 **Error Scenarios**: Test error handling and edge cases
- 🎯 **Integration Points**: Test all external integrations

## 🐛 Debugging Tests

### Common Issues
1. **Import Errors**: Ensure you're running from project root
2. **Missing Dependencies**: Install test requirements
3. **AWS Credentials**: Some tests require AWS access
4. **MCP Servers**: Integration tests need MCP servers running

### Debug Commands
```bash
# Run with debug output
python -m pytest tests/ -v -s

# Run specific test with debug
python -m pytest tests/cdk/test_cdk_analysis.py -v -s

# Run with logging
python -m pytest tests/ --log-cli-level=DEBUG
```

## 📝 Adding New Tests

### Test Naming Convention
- **File Names**: `test_<feature_name>.py`
- **Function Names**: `test_<specific_functionality>`
- **Class Names**: `Test<FeatureName>`

### Test Structure
```python
def test_feature_functionality():
    """Test description"""
    # Arrange
    setup_test_data()
    
    # Act
    result = function_under_test()
    
    # Assert
    assert result.status == "success"
    assert result.data is not None
```

### Test Categories
- **Unit Tests**: Test individual functions/classes
- **Integration Tests**: Test component interactions
- **End-to-End Tests**: Test complete workflows
- **Performance Tests**: Test performance characteristics

## 🎯 Test Goals

### Quality Assurance
- ✅ **Functionality**: All features work as expected
- ✅ **Reliability**: Tests catch regressions
- ✅ **Performance**: Tests validate performance requirements
- ✅ **Security**: Tests verify safety features

### Development Support
- ✅ **Fast Feedback**: Quick test execution
- ✅ **Clear Failures**: Descriptive error messages
- ✅ **Easy Debugging**: Clear test structure
- ✅ **Maintainable**: Well-organized test code

---

**Happy Testing! 🧪✨**
