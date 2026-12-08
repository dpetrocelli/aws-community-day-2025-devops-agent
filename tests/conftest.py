"""
Shared pytest configuration.

By default the suite is fully offline: AWS credentials are hidden from the test
process so nothing can reach (or be billed by) a real AWS account, and the
live/integration modules are not collected. Set RUN_LIVE_TESTS=1 to run
everything against your own AWS and GitHub configuration (make test-all).
"""

import os
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

LIVE = os.getenv("RUN_LIVE_TESTS", "").lower() in ("1", "true", "yes")

# Modules that talk to real services (AWS, Bedrock, GitHub, MCP servers fetched with
# uvx). Several of them are scripts that run at import time.
LIVE_ONLY = [
    "integration/*",
    "unit/test_terraform_mcp.py",
    "unit/test_strands_mcp.py",
]

collect_ignore_glob = [] if LIVE else LIVE_ONLY

if not LIVE:
    for name in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_ENDPOINT_URL",
        "GITHUB_PERSONAL_ACCESS_TOKEN",
        "GITHUB_TOKEN",
        "STRANDS_MODEL",
        "BEDROCK_MODEL_ID",
        "MODEL_PROVIDER",
    ):
        os.environ.pop(name, None)
    os.environ["AWS_CONFIG_FILE"] = os.devnull
    os.environ["AWS_SHARED_CREDENTIALS_FILE"] = os.devnull
    os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
    os.environ["MCP_DISABLED"] = "true"


def pytest_report_header(config):
    mode = "LIVE (real AWS/GitHub)" if LIVE else "offline (AWS credentials hidden, live modules skipped)"
    return f"aws-devops-agent test mode: {mode}"
