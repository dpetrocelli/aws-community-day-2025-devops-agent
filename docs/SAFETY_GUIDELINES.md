# 🔒 Safety Guidelines - AWS DevOps Agent

## Critical Security Measures

This document outlines the comprehensive safety measures implemented in the AWS DevOps Agent to prevent unauthorized actions and ensure user control over all potentially dangerous operations.

## 🚨 CRITICAL SAFETY RULES

### 1. **NEVER Create PRs Without Explicit Consent**
- ❌ **FORBIDDEN**: Automatic PR creation
- ✅ **REQUIRED**: Explicit user approval for any PR creation
- 🔒 **ENFORCED**: All PR functions require `user_consent=True` parameter

### 2. **NEVER Modify Infrastructure Without Permission**
- ❌ **FORBIDDEN**: Automatic infrastructure changes
- ✅ **REQUIRED**: User must explicitly approve all modifications
- 🔒 **ENFORCED**: Safety checks prevent unauthorized actions

### 3. **NEVER Push Code Without Consent**
- ❌ **FORBIDDEN**: Automatic pushes to repositories
- ✅ **REQUIRED**: Explicit approval for any code changes
- 🔒 **ENFORCED**: All write operations require consent

## 🛡️ Safety Implementation

### Message-Level Protection

Before a message reaches the model, the agent looks for requests that write to GitHub
or change infrastructure. The patterns are matched as whole words (see
`DANGEROUS_PATTERNS` in `src/aws_devops_agent/main.py`): pull request, PR, push,
commit, merge, deploy, `terraform apply`, modify, and "update/change the
infrastructure, repository, code, stack or resources".

A message that matches is not sent to the model until the user confirms:

| Mode | How to confirm |
|---|---|
| Interactive (`make run`) | The agent asks; type `yes` |
| Single query (`make query`) | Add `AGENT_CONFIRM=yes` (or `--yes` when calling `main.py` directly) |

Without confirmation the answer is `SAFETY CHECK FAILED` and nothing else happens.

### Tool-Level Protection

The message check alone would not stop the model from deciding, on its own, to open a
pull request while answering a read-only question (it happened while building this
project). So the CLI also sets a consent flag for every message: the GitHub write tools
(`create_optimization_pull_request`, `update_iac_via_github`) answer
`"status": "consent_required"` and do nothing unless the current message was a write
request that the user confirmed.

When the tools are used as a library or behind an API there is no CLI to ask, and the
flag is not managed: the caller is responsible for consent
(`set_github_write_consent(False)` forbids writes).

### Dry Run for GitHub Writes

`create_optimization_pull_request` and `update_iac_via_github` only write to GitHub
when a token is configured and `GITHUB_DRY_RUN` is not set. Otherwise they return
`"status": "dry_run"` with the branch, file and pull request they would have created.
`update_iac_via_github` never commits to `main`/`master`: it always creates a branch.

### System Prompt Protection

The system prompt explicitly prohibits automatic actions:

```
IMPORTANTE - REGLAS DE SEGURIDAD CRÍTICAS:
- NUNCA crees PRs, commits, o pushes sin consentimiento explícito del usuario
- SIEMPRE pregunta antes de realizar cualquier acción que modifique código o infraestructura
- Solo proporciona análisis, recomendaciones y preparación de cambios
- Los usuarios deben aprobar explícitamente cualquier acción antes de ejecutarla
```

## 🔍 Protected Functions

### GitHub Integration Functions
- `create_optimization_pull_request()` - Requires `user_consent=True`
- `update_iac_via_github()` - Requires `user_consent=True`
- `create_pull_request()` - Requires `user_consent=True`
- `create_terraform_security_pr()` - Requires `user_consent=True`

### Safety Checks Applied
1. **Parameter Validation**: All dangerous functions check `user_consent` parameter
2. **Message Analysis**: Incoming messages are scanned for dangerous patterns
3. **Function Blocking**: Functions return error if consent not provided
4. **Clear Messaging**: Users receive clear safety warnings and recommendations

## 📋 Safe Operations (No Consent Required)

These operations are considered safe and don't require explicit consent:

- **Analysis**: `analyze_*`, `scan_*`, `check_*`, `validate_*`
- **Monitoring**: `monitor_*`, `list_*`, `get_*`, `read_*`
- **Reporting**: `generate_report`, `prepare_recommendations`
- **Review**: `review_*`, `inspect_*`, `examine_*`

## ⚠️ Dangerous Operations (Consent Required)

These operations require explicit user consent:

- **Creation**: `create_*`, `generate_*` (when modifying)
- **Modification**: `update_*`, `modify_*`, `change_*`, `alter_*`
- **Deployment**: `deploy_*`, `push_*`, `commit_*`
- **Infrastructure**: Any operation that changes AWS resources
- **Code**: Any operation that modifies repository code

## 🚨 Emergency Safety Override

If a dangerous action is detected without consent, the agent will:

1. **Block the action immediately**
2. **Display a clear safety warning**
3. **Ask for explicit user confirmation**
4. **Provide clear instructions for safe operation**

## 🔧 Configuration

Safety settings can be configured in `src/aws_devops_agent/config/safety_config.py`:

```python
@dataclass
class SafetyConfig:
    require_explicit_consent_for_prs: bool = True
    require_explicit_consent_for_commits: bool = True
    require_explicit_consent_for_pushes: bool = True
    require_explicit_consent_for_infrastructure_changes: bool = True
```

## 📖 Usage Examples

### ✅ Safe Usage
```
User: "Analyze my AWS costs"
Agent: [Proceeds safely - analysis only]

User: "Check security compliance for my EC2 instances"
Agent: [Proceeds safely - read-only operation]
```

### ⚠️ Write Request Without Confirmation (Blocked)
```
$ make query QUERY="Create a pull request with cost optimizations"
🔒 SAFETY CHECK FAILED
⚠️  DANGER: Message contains 'pull request' which requires explicit user consent!
```

### ✅ Write Request With Confirmation
```
$ make query QUERY="Create a pull request in my-org/infra with cost optimizations" AGENT_CONFIRM=yes

# Interactive mode asks instead:
👤 AWS DevOps> Create a pull request in my-org/infra with cost optimizations
🔒 ⚠️  DANGER: Message contains 'pull request' which requires explicit user consent!
   Type 'yes' to confirm, anything else to cancel: yes
```

### 🧪 Rehearsal (Dry Run)
```
$ make example TYPE=pr     # sets GITHUB_DRY_RUN=true: nothing is sent to GitHub
```

## 🛠️ Development Guidelines

When adding new functions:

1. **Check if function modifies anything** (code, infrastructure, data)
2. **If yes, add `user_consent: bool = False` parameter**
3. **Add safety check at function start**
4. **Update function documentation with safety warnings**
5. **Test safety behavior thoroughly**

## 🔍 Testing Safety

Run safety tests:

```bash
# Test dangerous message detection
python -c "
from src.aws_devops_agent.main import AWSDevOpsAgentV2
agent = AWSDevOpsAgentV2()
print(agent._check_message_safety('create a pull request'))
"

# Test function safety
python -c "
from src.aws_devops_agent.tools.github.integration import create_optimization_pull_request
result = create_optimization_pull_request('test/repo', 'cost', {}, user_consent=False)
print(result)
"
```

## 📞 Support

If you encounter any safety issues:

1. **Check the safety configuration**
2. **Verify user consent is properly provided**
3. **Review function documentation**
4. **Test with explicit consent parameters**

## 🎯 Summary

The AWS DevOps Agent now implements comprehensive safety measures:

- ✅ **No automatic PR creation**
- ✅ **No automatic infrastructure changes**
- ✅ **No automatic code modifications**
- ✅ **Explicit consent required for all dangerous operations**
- ✅ **Clear safety warnings and recommendations**
- ✅ **Message-level safety checking**
- ✅ **Function-level safety validation**

**Remember: Safety first! Always ask for explicit user consent before performing any potentially dangerous operations.**
