"""
GitHub Integration Tools - MCP Client Based
Simple wrapper functions that use GitHub MCP Server
"""

import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from datetime import datetime
from strands import tool

# Import MCP client for GitHub MCP Server communication
try:
    from ...mcp_clients.mcp_client import mcp_client, parse_tool_result
except ImportError:
    mcp_client = None
    parse_tool_result = None


@tool
def check_repository_connectivity(repository: str) -> Dict[str, Any]:
    """
    Check if we can access a GitHub repository using MCP server
    
    Args:
        repository: GitHub repository (owner/repo format)
    
    Returns:
        Dict containing connectivity status and repository info
    """
    try:
        if not mcp_client:
            return {
                "status": "error",
                "error": "MCP client not available",
                "recommendation": "Ensure GitHub MCP server is running and configured"
            }
        
        # Parse repository
        if '/' not in repository:
            return {"status": "error", "error": "Repository must be in 'owner/repo' format"}
        
        owner, repo = repository.split('/', 1)
        
        # Get GitHub MCP client and test connectivity
        github_client = mcp_client.get_github_client()
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available",
                "recommendation": "Ensure GitHub MCP server is configured and running"
            }
        
        with github_client:
            # Test connectivity by getting basic repo info
            result = github_client.call_tool_sync(
                tool_use_id="test-repo-access",
                name="get_file_contents", 
                arguments={
                    "owner": owner,
                    "repo": repo,
                    "path": "/"
                }
            )
            
            # Also get user info to verify authentication
            user_info = github_client.call_tool_sync(
                tool_use_id="test-auth",
                name="get_me", 
                arguments={}
            )
            
            # Parse MCP response format
            if result and result.get("status") == "success":
                # Extract user info
                user_login = "unknown"
                if user_info and user_info.get("status") == "success" and user_info.get("content"):
                    try:
                        import json
                        user_data = json.loads(user_info["content"][0]["text"])
                        user_login = user_data.get("login", "unknown")
                    except:
                        pass
                
                return {
                    "status": "success",
                    "repository": repository,
                    "accessible": True,
                    "authenticated_user": user_login,
                    "repository_exists": True,
                    "test_timestamp": datetime.now().isoformat(),
                    "mcp_server": "GitHub MCP Server"
                }
            else:
                return {
                    "status": "error",
                    "repository": repository,
                    "accessible": False,
                    "error": "Cannot access repository",
                    "recommendation": "Check repository name and permissions"
                }
            
    except Exception as e:
        return {
            "status": "error", 
            "error": f"Failed to check repository connectivity: {str(e)}",
            "repository": repository
        }


@tool
def create_branch_simple(
    repository: str, 
    branch_name: str, 
    from_branch: str = "main"
) -> Dict[str, Any]:
    """
    Create a new branch in GitHub repository using MCP server
    
    Args:
        repository: GitHub repository (owner/repo format)
        branch_name: Name for the new branch
        from_branch: Source branch to create from (default: main)
    
    Returns:
        Dict containing branch creation results
    """
    try:
        if not mcp_client:
            return {
                "status": "error",
                "error": "MCP client not available"
            }
        
        # Parse repository
        if '/' not in repository:
            return {"status": "error", "error": "Repository must be in 'owner/repo' format"}
        
        owner, repo = repository.split('/', 1)

        refusal = _consent_refusal()
        if refusal:
            return refusal

        # Get GitHub MCP client and create branch
        github_client = mcp_client.get_github_client()
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available"
            }
        
        with github_client:
            result = github_client.call_tool_sync(
                tool_use_id="create-branch",
                name="create_branch", 
                arguments={
                    "owner": owner,
                    "repo": repo,
                    "branch": branch_name,
                    "from_branch": from_branch
                }
            )
            
            if result and result.get("status") == "success":
                return {
                    "status": "success",
                    "repository": repository,
                    "branch_name": branch_name,
                    "from_branch": from_branch,
                    "branch_url": f"https://github.com/{repository}/tree/{branch_name}",
                    "created_timestamp": datetime.now().isoformat()
                }
            else:
                return {
                    "status": "error",
                    "repository": repository,
                    "branch_name": branch_name,
                    "error": "Failed to create branch"
                }
            
    except Exception as e:
        return {
            "status": "error",
            "error": f"Failed to create branch: {str(e)}",
            "repository": repository,
            "branch_name": branch_name
        }


@tool
def get_repository_info(repository: str) -> Dict[str, Any]:
    """
    Get basic repository information using MCP server
    
    Args:
        repository: GitHub repository (owner/repo format)
    
    Returns:
        Dict containing repository information
    """
    try:
        if not mcp_client:
            return {
                "status": "error",
                "error": "MCP client not available"
            }
        
        # Parse repository
        if '/' not in repository:
            return {"status": "error", "error": "Repository must be in 'owner/repo' format"}
        
        owner, repo = repository.split('/', 1)
        
        # Get GitHub MCP client
        github_client = mcp_client.get_github_client()
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available"
            }
        
        with github_client:
            # Get repository root to check basic info
            repo_result = github_client.call_tool_sync(
                tool_use_id="get-repo-info",
                name="get_file_contents", 
                arguments={
                    "owner": owner,
                    "repo": repo,
                    "path": "/"
                }
            )
            
            # Get branches list
            branches_result = github_client.call_tool_sync(
                tool_use_id="list-branches",
                name="list_branches", 
                arguments={
                    "owner": owner,
                    "repo": repo
                }
            )
            
            if repo_result and repo_result.get("status") == "success":
                branches = []
                if branches_result and branches_result.get("status") == "success" and branches_result.get("content"):
                    try:
                        import json
                        branches_data = json.loads(branches_result["content"][0]["text"])
                        branches = branches_data if isinstance(branches_data, list) else []
                    except:
                        branches = []
                
                return {
                    "status": "success",
                    "repository": repository,
                    "owner": owner,
                    "repo": repo,
                    "accessible": True,
                    "branches": [branch.get("name", "") for branch in branches] if branches else [],
                    "branch_count": len(branches),
                    "scan_timestamp": datetime.now().isoformat(),
                    "repository_url": f"https://github.com/{repository}"
                }
            else:
                return {
                    "status": "error",
                    "repository": repository,
                    "error": "Cannot access repository",
                    "accessible": False
                }
            
    except Exception as e:
        return {
            "status": "error",
            "error": f"Failed to get repository info: {str(e)}",
            "repository": repository
        }


@tool
def list_repository_branches(repository: str, page: int = 1, per_page: int = 30) -> Dict[str, Any]:
    """
    List branches in a GitHub repository using MCP server
    
    Args:
        repository: GitHub repository (owner/repo format)  
        page: Page number for pagination (default: 1)
        per_page: Results per page (default: 30, max: 100)
    
    Returns:
        Dict containing list of branches
    """
    try:
        if not mcp_client:
            return {
                "status": "error",
                "error": "MCP client not available"
            }
        
        # Parse repository
        if '/' not in repository:
            return {"status": "error", "error": "Repository must be in 'owner/repo' format"}
        
        owner, repo = repository.split('/', 1)
        
        # Get GitHub MCP client
        github_client = mcp_client.get_github_client()
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available"
            }
        
        with github_client:
            # List branches using MCP
            result = github_client.call_tool_sync(
                tool_use_id="list-repo-branches",
                name="list_branches", 
                arguments={
                    "owner": owner,
                    "repo": repo,
                    "page": page,
                    "perPage": min(per_page, 100)
                }
            )
            
            if result and result.get("status") == "success" and result.get("content"):
                try:
                    import json
                    branches = json.loads(result["content"][0]["text"])
                    if not isinstance(branches, list):
                        branches = []
                except:
                    branches = []
                
                return {
                    "status": "success",
                    "repository": repository,
                    "page": page,
                    "per_page": per_page,
                    "total_branches": len(branches),
                    "branches": [
                        {
                            "name": branch.get("name", "") if isinstance(branch, dict) else str(branch),
                            "protected": branch.get("protected", False) if isinstance(branch, dict) else False,
                            "commit_sha": branch.get("commit", {}).get("sha", "unknown") if isinstance(branch, dict) else "unknown"
                        }
                        for branch in branches
                    ],
                    "branch_names": [branch.get("name", "") if isinstance(branch, dict) else str(branch) for branch in branches],
                    "scan_timestamp": datetime.now().isoformat()
                }
            else:
                return {
                    "status": "error",
                    "repository": repository,
                    "error": "Failed to list branches"
                }
            
    except Exception as e:
        return {
            "status": "error",
            "error": f"Failed to list repository branches: {str(e)}",
            "repository": repository
        }


def _github_token_configured() -> bool:
    """True when a GitHub token is available in the environment or the project config file."""
    if os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN"):
        return True
    config_file = Path("src/aws_devops_agent/config/.env")
    try:
        return any(
            line.startswith("GITHUB_PERSONAL_ACCESS_TOKEN=") and line.split("=", 1)[1].strip()
            for line in config_file.read_text().splitlines()
        )
    except OSError:
        return False


def github_dry_run_reason() -> Optional[str]:
    """
    Why GitHub write operations are previewed instead of executed, or None when they
    run for real. GITHUB_DRY_RUN=true forces a preview; so does a missing token.
    """
    if os.getenv("GITHUB_DRY_RUN", "").strip().lower() in ("1", "true", "yes"):
        return "GITHUB_DRY_RUN is set"
    if not _github_token_configured():
        return "GITHUB_PERSONAL_ACCESS_TOKEN is not configured"
    return None


# Consent for GitHub write tools. None: not managed (library or API use, the caller is
# responsible). The CLI sets it for every message: True only when the user confirmed a
# write request, False otherwise.
_write_consent: Optional[bool] = None


def set_github_write_consent(value: Optional[bool]) -> None:
    """Allow (True), forbid (False) or stop managing (None) GitHub write operations."""
    global _write_consent
    _write_consent = value


# Number of times a GitHub write tool was invoked (the CLI uses it to notice that a
# confirmed write request ended without the model calling any of them).
_write_tool_calls = 0


def github_write_tool_calls() -> int:
    return _write_tool_calls


def _consent_refusal() -> Optional[Dict[str, Any]]:
    """Error result when the current message was not confirmed as a write request."""
    global _write_tool_calls
    _write_tool_calls += 1
    if _write_consent is False:
        return {
            "status": "consent_required",
            "error": "The user did not ask for a GitHub write action in this message, so nothing was done.",
            "recommendation": (
                "Do not retry. Tell the user what you would change and that they can ask "
                "explicitly for a pull request, which they will be asked to confirm."
            ),
        }
    return None


def _split_repository(repository: str) -> Optional[Tuple[str, str]]:
    owner, _, repo = (repository or "").partition("/")
    return (owner, repo) if owner and repo and "/" not in repo else None


def _call_github(github_client: Any, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Call one GitHub MCP tool and normalize the answer to {"status", "data"|"error"}."""
    result = github_client.call_tool_sync(tool_use_id=f"github-{name}", name=name, arguments=arguments)
    return parse_tool_result(result)


@tool
def create_optimization_pull_request(
    repository: str,
    title: str,
    description: str,
    base_branch: str = "main",
    head_branch: str = None,
    file_path: str = None,
    file_content: str = None
) -> Dict[str, Any]:
    """
    Create a pull request with optimization or security recommendations.

    Creates a branch, commits one file to it (the recommendations as Markdown, or the
    file given in file_path/file_content) and opens the pull request. Only call this
    after the user explicitly asked for a pull request.

    Without a GitHub token, or with GITHUB_DRY_RUN=true, nothing is sent to GitHub:
    the result has status "dry_run" and describes what would have been created.

    Args:
        repository: GitHub repository in format 'owner/repo'
        title: PR title
        description: PR description with the recommendations (Markdown)
        base_branch: Target branch (default: main)
        head_branch: Source branch (auto-generated if not provided)
        file_path: Path of the file to commit (default: docs/optimization/<head_branch>.md)
        file_content: Content of that file (default: the PR description)

    Returns:
        Dict containing PR creation status and details
    """
    try:
        parsed = _split_repository(repository)
        if not parsed:
            return {"status": "error", "error": "Repository must be in 'owner/repo' format"}
        owner, repo = parsed

        refusal = _consent_refusal()
        if refusal:
            return refusal

        if not head_branch:
            head_branch = f"optimization-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        file_path = file_path or f"docs/optimization/{head_branch}.md"
        file_content = file_content or f"# {title}\n\n{description}\n"

        plan = {
            "repository": repository,
            "base_branch": base_branch,
            "head_branch": head_branch,
            "title": title,
            "description": description,
            "files": [{"path": file_path, "bytes": len(file_content.encode("utf-8"))}],
        }

        dry_run_reason = github_dry_run_reason()
        if dry_run_reason:
            return {
                "status": "dry_run",
                "message": f"Dry run ({dry_run_reason}): nothing was sent to GitHub.",
                "would_do": [
                    f"Create branch '{head_branch}' from '{base_branch}' in {repository}",
                    f"Commit '{file_path}' to '{head_branch}'",
                    f"Open pull request '{title}' ({head_branch} -> {base_branch})",
                ],
                "pull_request_preview": plan,
                "how_to_run_for_real": "Set GITHUB_PERSONAL_ACCESS_TOKEN (and leave GITHUB_DRY_RUN unset)",
                "data_source": "Dry run (no GitHub call)",
            }

        github_client = mcp_client.get_github_client() if mcp_client else None
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available",
                "suggestion": "Ensure GitHub MCP server is running and configured",
            }

        with github_client:
            branch = _call_github(github_client, "create_branch", {
                "owner": owner, "repo": repo, "branch": head_branch, "from_branch": base_branch,
            })
            if branch["status"] != "success":
                return {
                    "status": "error",
                    "error": f"Failed to create branch: {branch.get('error')}",
                    "suggestion": "Check repository permissions and branch name",
                }

            commit = _call_github(github_client, "create_or_update_file", {
                "owner": owner, "repo": repo, "branch": head_branch, "path": file_path,
                "content": file_content, "message": title,
            })
            if commit["status"] != "success":
                return {
                    "status": "error",
                    "error": f"Branch '{head_branch}' was created but the commit failed: {commit.get('error')}",
                    "branch_created": head_branch,
                }

            pull_request = _call_github(github_client, "create_pull_request", {
                "owner": owner, "repo": repo, "title": title, "body": description,
                "head": head_branch, "base": base_branch,
            })
            if pull_request["status"] != "success":
                return {
                    "status": "error",
                    "error": f"Branch '{head_branch}' was pushed but the pull request failed: {pull_request.get('error')}",
                    "branch_created": head_branch,
                }

        data = pull_request.get("data") if isinstance(pull_request.get("data"), dict) else {}
        return {
            "status": "success",
            **plan,
            "branch_created": head_branch,
            "pr_number": data.get("number"),
            "pr_url": data.get("html_url") or data.get("url"),
            "data_source": "GitHub MCP Server",
        }

    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "suggestion": "Check GitHub MCP server connection and repository permissions"
        }


@tool
def update_iac_via_github(
    repository: str,
    file_path: str,
    content: str,
    commit_message: str,
    branch: str = None
) -> Dict[str, Any]:
    """
    Commit a new Infrastructure as Code file to a new branch of a GitHub repository.
    It never writes to the default branch: open a pull request from the returned branch.

    Without a GitHub token, or with GITHUB_DRY_RUN=true, nothing is sent to GitHub
    and the result has status "dry_run".

    Args:
        repository: GitHub repository in format 'owner/repo'
        file_path: Path of the IaC file to create
        content: Content for the file
        commit_message: Commit message describing the changes
        branch: Branch to create and commit to (auto-generated if not provided)

    Returns:
        Dict containing update status and details
    """
    try:
        parsed = _split_repository(repository)
        if not parsed:
            return {"status": "error", "error": "Repository must be in 'owner/repo' format"}
        owner, repo = parsed

        refusal = _consent_refusal()
        if refusal:
            return refusal

        if not branch or branch in ("main", "master"):
            branch = f"iac-update-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

        summary = {
            "repository": repository,
            "file_path": file_path,
            "branch": branch,
            "commit_message": commit_message,
            "content_preview": content[:200] + "..." if len(content) > 200 else content,
        }

        dry_run_reason = github_dry_run_reason()
        if dry_run_reason:
            return {
                "status": "dry_run",
                "message": f"Dry run ({dry_run_reason}): nothing was sent to GitHub.",
                "would_do": [
                    f"Create branch '{branch}' in {repository}",
                    f"Commit '{file_path}' with message '{commit_message}'",
                ],
                **summary,
                "data_source": "Dry run (no GitHub call)",
            }

        github_client = mcp_client.get_github_client() if mcp_client else None
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available",
                "suggestion": "Ensure GitHub MCP server is running and configured",
            }

        with github_client:
            created = _call_github(github_client, "create_branch", {"owner": owner, "repo": repo, "branch": branch})
            if created["status"] != "success":
                return {"status": "error", "error": f"Failed to create branch: {created.get('error')}", **summary}
            commit = _call_github(github_client, "create_or_update_file", {
                "owner": owner, "repo": repo, "branch": branch, "path": file_path,
                "content": content, "message": commit_message,
            })
            if commit["status"] != "success":
                return {"status": "error", "error": f"Commit failed: {commit.get('error')}", **summary}

        return {
            "status": "success",
            **summary,
            "branch_url": f"https://github.com/{repository}/tree/{branch}",
            "next_steps": [f"Open a pull request from '{branch}' (create_optimization_pull_request or the GitHub UI)"],
            "data_source": "GitHub MCP Server",
        }

    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "suggestion": "Check GitHub MCP server connection and repository permissions"
        }


@tool
def list_infrastructure_repositories(
    organization: str = None,
    search_term: str = "infrastructure"
) -> Dict[str, Any]:
    """
    List repositories that contain infrastructure code

    Args:
        organization: GitHub organization or user name (optional)
        search_term: Search term to filter repositories (default: "infrastructure")

    Returns:
        Dict containing list of infrastructure repositories
    """
    try:
        github_client = mcp_client.get_github_client() if mcp_client else None
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available",
                "suggestion": "Set GITHUB_PERSONAL_ACCESS_TOKEN and make sure the GitHub MCP server is installed",
            }

        query = f"{search_term} org:{organization}" if organization else search_term
        with github_client:
            result = _call_github(github_client, "search_repositories", {"query": query, "perPage": 30})
        if result["status"] != "success":
            return {"status": "error", "error": f"Repository search failed: {result.get('error')}", "query": query}

        data = result.get("data")
        items = data.get("items", []) if isinstance(data, dict) else data if isinstance(data, list) else []
        repositories = [
            {
                "full_name": item.get("full_name") or item.get("name"),
                "description": item.get("description"),
                "private": item.get("private"),
                "url": item.get("html_url"),
                "default_branch": item.get("default_branch"),
            }
            for item in items if isinstance(item, dict)
        ]
        return {
            "status": "success",
            "organization": organization,
            "search_term": search_term,
            "total_repositories": len(repositories),
            "repositories": repositories,
            "data_source": "GitHub MCP Server",
        }

    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "suggestion": "Check GitHub MCP server connection and organization permissions"
        }


@tool
def monitor_infrastructure_prs(
    repository: str,
    status: str = "open"
) -> Dict[str, Any]:
    """
    List pull requests of an infrastructure repository

    Args:
        repository: GitHub repository in format 'owner/repo'
        status: PR status to filter by (open, closed, all)

    Returns:
        Dict containing the pull requests and their state
    """
    try:
        parsed = _split_repository(repository)
        if not parsed:
            return {"status": "error", "error": "Repository must be in 'owner/repo' format"}
        owner, repo = parsed

        github_client = mcp_client.get_github_client() if mcp_client else None
        if not github_client:
            return {
                "status": "error",
                "error": "GitHub MCP client not available",
                "suggestion": "Set GITHUB_PERSONAL_ACCESS_TOKEN and make sure the GitHub MCP server is installed",
            }

        with github_client:
            result = _call_github(github_client, "list_pull_requests", {
                "owner": owner, "repo": repo, "state": status, "perPage": 30,
            })
        if result["status"] != "success":
            return {"status": "error", "error": f"Could not list pull requests: {result.get('error')}", "repository": repository}

        data = result.get("data")
        items = data if isinstance(data, list) else data.get("items", []) if isinstance(data, dict) else []
        pull_requests = [
            {
                "number": item.get("number"),
                "title": item.get("title"),
                "state": item.get("state"),
                "draft": item.get("draft"),
                "author": (item.get("user") or {}).get("login"),
                "url": item.get("html_url"),
                "created_at": item.get("created_at"),
            }
            for item in items if isinstance(item, dict)
        ]
        return {
            "status": "success",
            "repository": repository,
            "status_filter": status,
            "total_pull_requests": len(pull_requests),
            "pull_requests": pull_requests,
            "data_source": "GitHub MCP Server",
        }

    except Exception as e:
        return {
            "status": "error",
            "error": str(e),
            "suggestion": "Check GitHub MCP server connection and repository permissions"
        }
