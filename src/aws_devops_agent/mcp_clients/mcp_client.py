"""
Unified MCP Client for AWS DevOps Agent
Follows Strands SDK best practices and naming conventions

Server packages, startup timeout and the environment handed to each MCP server
are configurable through environment variables:

    MCP_STARTUP_TIMEOUT           seconds to wait for a server to initialize (default 60;
                                  the first `uvx` run downloads the package and can be slow)
    MCP_COST_EXPLORER_SERVER      default awslabs.billing-cost-management-mcp-server@latest
    MCP_CLOUDWATCH_SERVER         default awslabs.cloudwatch-mcp-server@latest
    MCP_PRICING_SERVER            default awslabs.aws-pricing-mcp-server@latest
    MCP_DISABLED                  "true" or a comma separated list (cost_explorer,cloudwatch,pricing)
                                  to skip MCP servers and use the boto3 fallback directly
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

# Import Strands MCP SDK - this is the recommended approach
try:
    from mcp import stdio_client, StdioServerParameters
    from strands.tools.mcp import MCPClient
    MCP_AVAILABLE = True
except ImportError:
    print("⚠️  Strands MCP SDK not available")
    MCP_AVAILABLE = False

# Environment variables forwarded to MCP servers. The stdio transport starts servers
# with a minimal environment, so credentials and endpoint overrides must be passed on.
_PASSTHROUGH_ENV = (
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_PROFILE",
    "AWS_ENDPOINT_URL",
    "AWS_CONFIG_FILE",
    "AWS_SHARED_CREDENTIALS_FILE",
    "AWS_CA_BUNDLE",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
)

# The original awslabs.cost-explorer-mcp-server package was withdrawn from PyPI and
# superseded by awslabs.billing-cost-management-mcp-server.
DEFAULT_SERVERS = {
    "cost_explorer": ("MCP_COST_EXPLORER_SERVER", "awslabs.billing-cost-management-mcp-server@latest"),
    "cloudwatch": ("MCP_CLOUDWATCH_SERVER", "awslabs.cloudwatch-mcp-server@latest"),
    "pricing": ("MCP_PRICING_SERVER", "awslabs.aws-pricing-mcp-server@latest"),
}

DEFAULT_STARTUP_TIMEOUT = 60


def get_startup_timeout() -> int:
    """Seconds to wait for an MCP server to start (MCP_STARTUP_TIMEOUT, default 60)."""
    try:
        return max(1, int(os.getenv("MCP_STARTUP_TIMEOUT", str(DEFAULT_STARTUP_TIMEOUT))))
    except ValueError:
        return DEFAULT_STARTUP_TIMEOUT


def is_server_disabled(name: str) -> bool:
    """True when the given MCP server is switched off through MCP_DISABLED."""
    value = os.getenv("MCP_DISABLED", "").strip().lower()
    if value in ("1", "true", "yes", "all"):
        return True
    return name in {item.strip() for item in value.split(",") if item.strip()}


def build_server_env(region: str) -> Dict[str, str]:
    """Environment for an AWS MCP server: region plus whatever AWS settings are set here."""
    env = {
        "AWS_REGION": region,
        "AWS_DEFAULT_REGION": region,
        "FASTMCP_LOG_LEVEL": os.getenv("FASTMCP_LOG_LEVEL", "ERROR"),
    }
    for key in _PASSTHROUGH_ENV:
        value = os.getenv(key)
        if value:
            env[key] = value
    return env


GITHUB_MCP_BINARY = "./github-mcp-server/github-mcp-server"
GITHUB_MCP_IMAGE = "ghcr.io/github/github-mcp-server"


def _github_server_command() -> Optional[Tuple[str, List[str]]]:
    """
    How to start the GitHub MCP server, in order of preference:
    GITHUB_MCP_COMMAND (full command line), the binary built by `make mcp-install`,
    or the official Docker image. None when none of them is available.
    """
    override = os.getenv("GITHUB_MCP_COMMAND", "").strip()
    if override:
        parts = shlex.split(override)
        return parts[0], parts[1:]
    if os.path.isfile(GITHUB_MCP_BINARY) and os.access(GITHUB_MCP_BINARY, os.X_OK):
        return GITHUB_MCP_BINARY, ["stdio"]
    if shutil.which("docker"):
        return "docker", ["run", "-i", "--rm", "-e", "GITHUB_PERSONAL_ACCESS_TOKEN", GITHUB_MCP_IMAGE]
    return None


def parse_tool_result(result: Any) -> Dict[str, Any]:
    """Normalize a Strands MCPToolResult into {"status", "data"} / {"status", "error"}."""
    if not isinstance(result, dict):
        return {"status": "error", "error": f"Unexpected MCP result type: {type(result).__name__}"}

    data: Any = result.get("structuredContent")
    if data is None:
        texts = [block["text"] for block in result.get("content", []) if isinstance(block, dict) and "text" in block]
        raw = "\n".join(texts)
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            data = {"text": raw}

    if result.get("status") != "success":
        message = data.get("text") if isinstance(data, dict) and "text" in data else json.dumps(data, default=str)
        return {"status": "error", "error": message or "MCP tool call failed"}
    if isinstance(data, dict) and data.get("status") == "error":
        return {"status": "error", "error": str(data.get("message") or data.get("error") or data)}
    if isinstance(data, dict) and "data" in data and data.get("status") == "success":
        data = data["data"]
    return {"status": "success", "data": data}


class DevOpsMCPClient:
    """
    Unified MCP Client for AWS DevOps operations
    Follows Strands SDK patterns and best practices
    """

    def __init__(self):
        self.aws_region = os.getenv("AWS_DEFAULT_REGION") or os.getenv("AWS_REGION") or "us-east-1"
        self.aws_profile = os.getenv("AWS_PROFILE", "default")
        self.clients: Dict[str, MCPClient] = {}

        if not MCP_AVAILABLE:
            raise ImportError("Strands MCP SDK not available")

    # ------------------------------------------------------------------
    # Client factories
    # ------------------------------------------------------------------
    def _get_aws_server_client(self, name: str) -> Optional[MCPClient]:
        """Create (once) the MCPClient for one of the uvx-distributed AWS MCP servers."""
        if name in self.clients:
            return self.clients[name]
        if is_server_disabled(name):
            return None
        if shutil.which("uvx") is None:
            print(f"⚠️  uvx not found: the {name} MCP server is unavailable (install uv: https://docs.astral.sh/uv/)")
            return None

        env_var, default_package = DEFAULT_SERVERS[name]
        package = os.getenv(env_var, default_package)
        env = build_server_env(self.aws_region)
        try:
            client = MCPClient(
                lambda: stdio_client(StdioServerParameters(command="uvx", args=[package], env=env)),
                startup_timeout=get_startup_timeout(),
            )
        except Exception as e:
            print(f"❌ Failed to create {name} MCP client: {e}")
            return None

        self.clients[name] = client
        return client

    def get_cost_explorer_client(self) -> Optional[MCPClient]:
        """Get or create the Cost Explorer (billing and cost management) MCP client"""
        return self._get_aws_server_client("cost_explorer")

    def get_cloudwatch_client(self) -> Optional[MCPClient]:
        """Get or create CloudWatch MCP client using Strands pattern"""
        return self._get_aws_server_client("cloudwatch")

    def get_pricing_client(self) -> Optional[MCPClient]:
        """Get or create AWS Pricing MCP client using Strands pattern"""
        return self._get_aws_server_client("pricing")

    def get_github_client(self) -> Optional[MCPClient]:
        """Get or create GitHub MCP client using Strands pattern"""
        if "github" not in self.clients:
            try:
                # Load GitHub token from config directory
                github_token = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")
                if not github_token:
                    # Try to read from config file
                    try:
                        config_path = "src/aws_devops_agent/config/.env"
                        if os.path.exists(config_path):
                            with open(config_path, 'r') as f:
                                for line in f:
                                    if line.startswith("GITHUB_PERSONAL_ACCESS_TOKEN="):
                                        github_token = line.split("=", 1)[1].strip()
                                        break
                    except Exception:
                        pass

                if not github_token:
                    print("⚠️  GITHUB_PERSONAL_ACCESS_TOKEN not found in environment or config")
                    return None

                launch = _github_server_command()
                if launch is None:
                    print(
                        "⚠️  GitHub MCP server not found: build it with 'make mcp-install', "
                        "install Docker, or set GITHUB_MCP_COMMAND"
                    )
                    return None
                command, args = launch
                server_env = {
                    "GITHUB_PERSONAL_ACCESS_TOKEN": github_token,
                    "FASTMCP_LOG_LEVEL": "ERROR",
                    "PATH": os.environ.get("PATH", ""),
                }

                mcp_client = MCPClient(
                    lambda: stdio_client(StdioServerParameters(command=command, args=args, env=server_env)),
                    startup_timeout=get_startup_timeout(),
                )

                self.clients["github"] = mcp_client
                print("✅ GitHub MCP client created")

            except Exception as e:
                print(f"❌ Failed to create GitHub MCP client: {e}")
                return None

        return self.clients.get("github")

    def get_all_clients(self) -> Dict[str, MCPClient]:
        """Get all available MCP clients"""
        return {
            "cost_explorer": self.get_cost_explorer_client(),
            "cloudwatch": self.get_cloudwatch_client(),
            "pricing": self.get_pricing_client(),
            "github": self.get_github_client()
        }

    # ------------------------------------------------------------------
    # Tool calls
    # ------------------------------------------------------------------
    def call_mcp_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None,
                      server: str = "cost_explorer") -> Dict[str, Any]:
        """
        Call one tool on an MCP server and return {"status": "success", "data": ...}
        or {"status": "error", "error": ...}. Never raises: startup failures and
        timeouts come back as an error with a hint on how to fix them.
        """
        getter = {
            "cost_explorer": self.get_cost_explorer_client,
            "cloudwatch": self.get_cloudwatch_client,
            "pricing": self.get_pricing_client,
            "github": self.get_github_client,
        }.get(server)
        if getter is None:
            return {"status": "error", "error": f"Unknown MCP server '{server}'"}
        if is_server_disabled(server):
            return {"status": "error", "error": f"MCP server '{server}' is disabled (MCP_DISABLED)"}

        client = getter()
        if client is None:
            return {"status": "error", "error": f"MCP server '{server}' is not available"}

        arguments = {k: v for k, v in (arguments or {}).items() if v is not None}
        try:
            with client:
                result = client.call_tool_sync(
                    tool_use_id=f"{server}-{tool_name}", name=tool_name, arguments=arguments
                )
        except Exception as e:
            return {
                "status": "error",
                "error": f"MCP server '{server}' failed: {e}",
                "suggestion": (
                    f"The server did not answer within {get_startup_timeout()}s or exited. "
                    "Raise MCP_STARTUP_TIMEOUT (the first uvx run downloads the package), "
                    "check AWS credentials/region, or set MCP_DISABLED to use boto3 directly."
                ),
            }
        return parse_tool_result(result)

    def get_cost_and_usage(self, start_date: str, end_date: str, granularity: str = "DAILY",
                           group_by: Optional[List[Any]] = None, metrics: Optional[List[str]] = None,
                           filter: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Cost Explorer GetCostAndUsage. Tries the billing MCP server first and falls back
        to boto3. `group_by` accepts dimension names ("SERVICE") or Cost Explorer
        GroupDefinition dicts. Returns {"status", "data": <GetCostAndUsage response>, "source"}.
        """
        metrics = metrics or ["BlendedCost"]
        groups = _normalize_group_by(group_by)

        response = self.call_mcp_tool("cost-explorer", {
            "operation": "getCostAndUsage",
            "start_date": start_date,
            "end_date": end_date,
            "granularity": granularity,
            "metrics": metrics,
            "group_by": groups or None,
            "filter": filter,
        })
        if response.get("status") == "success" and _has_results(response.get("data")):
            response["source"] = "AWS Cost Explorer via MCP server"
            return response

        mcp_error = response.get("error")
        try:
            import boto3

            params: Dict[str, Any] = {
                "TimePeriod": {"Start": start_date, "End": end_date},
                "Granularity": granularity,
                "Metrics": metrics,
            }
            if groups:
                params["GroupBy"] = groups
            if filter:
                params["Filter"] = filter
            data = boto3.client("ce", region_name="us-east-1").get_cost_and_usage(**params)
            data.pop("ResponseMetadata", None)
            return {"status": "success", "data": data, "source": "AWS Cost Explorer via boto3 (MCP fallback)"}
        except Exception as e:
            return {
                "status": "error",
                "error": f"Cost Explorer query failed. MCP: {mcp_error or 'no data'}. boto3: {e}",
                "suggestion": "Check AWS credentials and that Cost Explorer is enabled for the account",
            }

    def get_cost_forecast(self, start_date: str, end_date: str, metric: str = "BLENDED_COST",
                          granularity: str = "MONTHLY", prediction_interval_level: int = 80) -> Dict[str, Any]:
        """Cost Explorer GetCostForecast through the MCP server, with a boto3 fallback."""
        response = self.call_mcp_tool("cost-explorer", {
            "operation": "getCostForecast",
            "start_date": start_date,
            "end_date": end_date,
            "granularity": granularity,
            "metric": metric,
            "prediction_interval_level": prediction_interval_level,
        })
        if response.get("status") == "success":
            response["source"] = "AWS Cost Explorer via MCP server"
            return response

        mcp_error = response.get("error")
        try:
            import boto3

            data = boto3.client("ce", region_name="us-east-1").get_cost_forecast(
                TimePeriod={"Start": start_date, "End": end_date},
                Metric=metric,
                Granularity=granularity,
                PredictionIntervalLevel=prediction_interval_level,
            )
            data.pop("ResponseMetadata", None)
            return {"status": "success", "data": data, "source": "AWS Cost Explorer via boto3 (MCP fallback)"}
        except Exception as e:
            return {"status": "error", "error": f"Cost forecast failed. MCP: {mcp_error}. boto3: {e}"}

    def get_metric_data(self, namespace: str, metric_name: str, start_time: Optional[str] = None,
                        end_time: Optional[str] = None, dimensions: Optional[List[Dict[str, str]]] = None,
                        statistic: str = "Average", period: int = 3600,
                        region: Optional[str] = None) -> Dict[str, Any]:
        """
        CloudWatch datapoints for one metric, read with boto3 (GetMetricStatistics).
        Times are ISO-8601 strings; defaults to the last 24 hours.
        """
        try:
            import boto3

            end = _parse_time(end_time) or datetime.now(timezone.utc)
            start = _parse_time(start_time) or end - timedelta(hours=24)
            cloudwatch = boto3.client("cloudwatch", region_name=region or self.aws_region)
            response = cloudwatch.get_metric_statistics(
                Namespace=namespace,
                MetricName=metric_name,
                Dimensions=dimensions or [],
                StartTime=start,
                EndTime=end,
                Period=period,
                Statistics=[statistic],
            )
            datapoints = sorted(response.get("Datapoints", []), key=lambda point: point["Timestamp"])
            return {
                "status": "success",
                "source": "Amazon CloudWatch via boto3",
                "data": {
                    "namespace": namespace,
                    "metric_name": metric_name,
                    "statistic": statistic,
                    "datapoints": [
                        {"timestamp": point["Timestamp"].isoformat(), "value": point.get(statistic), "unit": point.get("Unit")}
                        for point in datapoints
                    ],
                },
            }
        except Exception as e:
            return {"status": "error", "error": f"CloudWatch metric query failed: {e}"}

    def close_all_clients(self):
        """Close all MCP clients"""
        for name, client in self.clients.items():
            if client:
                try:
                    client.stop(None, None, None)
                    print(f"✅ Closed {name} MCP client")
                except Exception as e:
                    print(f"⚠️  Error closing {name} MCP client: {e}")

        self.clients.clear()


def _normalize_group_by(group_by: Optional[List[Any]]) -> List[Dict[str, str]]:
    """Accept "SERVICE" or {"Type": "DIMENSION", "Key": "SERVICE"} (any key casing)."""
    groups: List[Dict[str, str]] = []
    for item in group_by or []:
        if isinstance(item, str):
            groups.append({"Type": "DIMENSION", "Key": item})
        elif isinstance(item, dict):
            lowered = {str(k).lower(): v for k, v in item.items()}
            if lowered.get("key"):
                groups.append({"Type": str(lowered.get("type", "DIMENSION")).upper(), "Key": lowered["key"]})
    return groups


def _has_results(data: Any) -> bool:
    return isinstance(data, dict) and any(key in data for key in ("ResultsByTime", "GroupedCosts", "results"))


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.astimezone()


# Create a singleton instance following Strands patterns
mcp_client = DevOpsMCPClient()
