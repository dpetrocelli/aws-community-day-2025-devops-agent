#!/usr/bin/env python3
"""
AWS DevOps Agent - Amazon Bedrock AgentCore Runtime entrypoint.

Serves the AgentCore Runtime HTTP contract through the bedrock-agentcore SDK:
  POST /invocations   run the agent        GET /ping   health check
on 0.0.0.0:8080. The same file runs in the container that AgentCore hosts and on a
laptop (see docs/AGENTCORE_DEPLOYMENT_GUIDE.md):

  MODEL_PROVIDER=bedrock (default)  Bedrock model, needs AWS credentials
  MODEL_PROVIDER=ollama             local Ollama model, no AWS account needed
  AWS_ENDPOINT_URL=http://...       send the AWS tool calls to a local emulator
"""

import logging
import os
import sys
import traceback
import uuid
from collections import OrderedDict
from pathlib import Path

# Repo checkout: <root>/deployment/bedrock/app.py -> <root>/src. In the container the
# package lives in /app/src and is already on PYTHONPATH.
_here = Path(__file__).resolve().parent
for _candidate in (_here / "src", _here.parent.parent / "src"):
    if (_candidate / "aws_devops_agent").is_dir():
        sys.path.insert(0, str(_candidate))
        break

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from strands import Agent

from aws_devops_agent.config import get_config
from aws_devops_agent.config.env_config import get_env_config, load_env_file
from aws_devops_agent.tools import *  # noqa: F401,F403
from aws_devops_agent.tools.aws_cost.multi_account import (
    execute_cross_account_operation,
    list_cross_account_resources,
    monitor_cross_account_compliance,
)
from aws_devops_agent.tools.aws_cost.optimization import compare_cost_periods_mcp, get_cost_forecast_mcp
from aws_devops_agent.tools.aws_cost.resources import (
    analyze_unused_resources,
    discover_cross_account_resources,
    get_resource_utilization_metrics,
    scan_live_aws_resources,
)
from aws_devops_agent.tools.github.integration import (
    list_infrastructure_repositories,
    monitor_infrastructure_prs,
    update_iac_via_github,
)

load_env_file()

MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "bedrock").strip().lower() or "bedrock"

# With Bedrock every setting must be explicit, so a deploy never runs on a default
# region or model. With a local model BEDROCK_MODEL_ID is not used, so it is not required.
try:
    env_config = get_env_config(strict_validation=(MODEL_PROVIDER == "bedrock"))
except EnvironmentError as e:
    print("Environment configuration failed:\n" + str(e))
    print("\nSet AWS_REGION, BEDROCK_MODEL_ID, PORT and HOST (see deployment/bedrock/.env.example),")
    print("or MODEL_PROVIDER=ollama to run with a local model.")
    sys.exit(1)

config = get_config()

logging.basicConfig(
    level=getattr(logging, env_config.log_level.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("aws_devops_agent.agentcore")


def build_model():
    """Bedrock model ID (resolved by Strands) or a local Ollama model."""
    if config.model_provider == "ollama":
        from strands.models.ollama import OllamaModel

        return OllamaModel(
            host=config.ollama_host,
            model_id=config.model.model_id,
            temperature=config.model.temperature,
            max_tokens=config.model.max_tokens,
        )
    return config.model.model_id


TOOLS = [
        # Cost Optimization Tools (AWS Pricing API)
        get_real_aws_pricing,
        analyze_price_optimization_opportunities,
        generate_cost_comparison_report,
        calculate_reserved_instance_savings,
        compare_instance_types,
        compare_pricing_models,
        compare_regions_pricing,
        suggest_cost_effective_alternatives,
        calculate_savings_potential,
        
        # Cost Explorer Tools (Real AWS Data via MCP)
        get_actual_aws_costs,
        get_cost_by_service,
        get_cost_trends,
        get_rightsizing_recommendations,
        get_reserved_instance_recommendations,
        analyze_cost_anomalies,
        analyze_usage_based_optimization,
        get_underutilized_resources,
        calculate_wasted_spend,
        generate_cost_optimization_report,
        get_cost_forecast_mcp,
        compare_cost_periods_mcp,
        
        # Live AWS Resources Tools
        scan_live_aws_resources,
        analyze_unused_resources,
        get_resource_utilization_metrics,
        discover_cross_account_resources,
        analyze_resource_costs,
        get_unused_resources,
        calculate_resource_utilization,
        
        # Infrastructure as Code Tools
        analyze_terraform_configuration,
        validate_cloudformation_template,
        scan_infrastructure_drift,
        generate_iac_best_practices_report,
        
        # CDK Analysis Tools
        analyze_cdk_project,
        synthesize_cdk_project,
        analyze_cdk_synthesized_output,
        generate_cdk_optimization_report,
        
        # Terraform Analysis Tools
        analyze_terraform_project,
        validate_terraform_configuration,
        plan_terraform_changes,
        analyze_terraform_state,
        generate_terraform_optimization_report,
        
        # Compliance and Security Tools
        validate_security_policies,
        check_compliance_standards,
        generate_compliance_report,
        scan_security_vulnerabilities,
        analyze_security_hub_findings,
        get_security_insights,
        analyze_security_posture,
        analyze_config_compliance,
        get_compliance_details,
        check_resource_compliance,
        analyze_inspector_findings,
        
        # Multi-Account Management Tools
        get_organization_costs,
        analyze_account_costs,
        generate_multi_account_report,
        list_cross_account_resources,
        execute_cross_account_operation,
        monitor_cross_account_compliance,
        
        # GitHub Integration Tools
        create_optimization_pull_request,
        update_iac_via_github,
        list_infrastructure_repositories,
        monitor_infrastructure_prs,
        
        # Document Generation Tools
        generate_document,
        generate_cost_analysis_document,
        generate_security_compliance_document,
        generate_infrastructure_document,
        generate_cdk_analysis_document,
        generate_terraform_analysis_document,
        list_generated_documents,
        get_document_info,
]

SYSTEM_PROMPT = """Eres un especialista en AWS DevOps desplegado en Bedrock Agent Core con acceso completo a APIs reales de AWS via servidores MCP.

TUS CAPACIDADES PRINCIPALES:
💰 OPTIMIZACIÓN DE COSTOS:
- Análisis de precios en tiempo real via AWS Pricing API
- Acceso REAL a AWS Cost Explorer con datos de facturación actuales
- Análisis de tendencias y breakdowns multi-cuenta via Cost Explorer API
- Recomendaciones de rightsizing y Reserved Instances basadas en datos reales
- Escaneo de recursos vivos para identificar recursos sin usar
- Métricas de utilización en tiempo real de todos los servicios AWS
- Análisis de anomalías de costos y optimización basada en uso
- Comparación de modelos de precios y regiones

🏗️ ANÁLISIS DE INFRAESTRUCTURA COMO CÓDIGO (IaC):
- Validación de configuraciones Terraform y CloudFormation
- Análisis completo de proyectos CDK con síntesis y optimización
- Detección de drift entre código y estado real
- Best practices y recomendaciones de seguridad
- Análisis de cumplimiento de estándares
- Planificación y análisis de cambios de Terraform

🔒 SEGURIDAD Y COMPLIANCE:
- Validación contra estándares SOC2, HIPAA, PCI-DSS, ISO27001
- Escaneo de vulnerabilidades de seguridad via Security Hub
- Análisis de políticas y configuraciones
- Reportes de compliance ejecutivos
- Análisis de Inspector y Config Compliance
- Insights de seguridad y postura de seguridad

🌐 GESTIÓN MULTI-CUENTA:
- Operaciones cross-account en organizaciones AWS
- Inventario de recursos en múltiples cuentas y regiones
- Análisis de costos organizacional
- Monitoreo de compliance centralizado
- Ejecución de operaciones en múltiples cuentas

📱 INTEGRACIÓN GITHUB:
- Generación automática de Pull Requests con optimizaciones
- Gestión de repositorios de infraestructura
- Automatización de CI/CD para IaC
- Monitoring de PRs de infraestructura

📄 GENERACIÓN DE DOCUMENTOS:
- Reportes ejecutivos de análisis de costos
- Documentos de compliance y seguridad
- Análisis de infraestructura y CDK
- Documentación de optimizaciones de Terraform

FLUJO DE TRABAJO CONVERSACIONAL:
1. Analiza la consulta del usuario en español/inglés
2. Determina qué herramientas usar y en qué secuencia
3. Ejecuta análisis usando datos reales de AWS via MCP
4. Combina resultados en una respuesta integral
5. NUNCA crea PRs automáticamente - SIEMPRE pide consentimiento explícito
6. Proporciona next steps accionables

IMPORTANTE:
- Siempre especifica que los datos provienen de APIs reales de AWS via MCP servers
- Incluye números específicos y ahorros en dólares
- NUNCA crees PRs, commits o pushes sin consentimiento explícito del usuario
- Proporciona executive summaries para stakeholders
- Mantén foco en ROI y value delivery

Responde de manera concisa pero completa, integrando múltiples fuentes de datos en un análisis coherente."""

MAX_SESSIONS = int(os.getenv("AGENT_MAX_SESSIONS", "32"))
_agents: "OrderedDict[str, Agent]" = OrderedDict()


def get_agent(session_id: str) -> Agent:
    """One Agent (one conversation history) per AgentCore session."""
    if session_id in _agents:
        _agents.move_to_end(session_id)
        return _agents[session_id]
    agent = Agent(
        model=build_model(),
        tools=TOOLS,
        system_prompt=SYSTEM_PROMPT,
        name="AWS DevOps Agent",
        description="AWS DevOps agent for cost optimization, IaC analysis and compliance validation",
        callback_handler=None,
    )
    _agents[session_id] = agent
    while len(_agents) > MAX_SESSIONS:
        _agents.popitem(last=False)
    return agent


app = BedrockAgentCoreApp(debug=env_config.debug_mode)


@app.entrypoint
def invoke(payload, context=None):
    """POST /invocations. Payload: {"prompt": "..."} (also accepts inputText / query)."""
    request_id = f"req_{uuid.uuid4().hex[:12]}"
    payload = payload if isinstance(payload, dict) else {}
    if isinstance(payload.get("input"), dict):  # {"input": {"prompt": ...}} form
        payload = payload["input"]
    user_message = payload.get("prompt") or payload.get("inputText") or payload.get("query")
    if not isinstance(user_message, str) or not user_message.strip():
        return {"status": "error", "error": 'Missing "prompt" in the request payload', "request_id": request_id}

    # AgentCore sends the session in X-Amzn-Bedrock-AgentCore-Runtime-Session-Id
    session_id = getattr(context, "session_id", None) or "default"
    logger.info("[%s] session=%s prompt=%s", request_id, session_id, user_message[:100])

    try:
        result = get_agent(session_id)(user_message)
        return {
            "response": str(result).strip(),
            "status": "success",
            "agent": "AWS DevOps Agent",
            "request_id": request_id,
            "session_id": session_id,
            "model_provider": config.model_provider,
            "model_id": config.model.model_id,
        }
    except Exception as e:  # the runtime answers 200 with the error so callers see the cause
        logger.error("[%s] %s\n%s", request_id, e, traceback.format_exc())
        return {
            "response": f"Error processing request: {e}",
            "status": "error",
            "error": str(e),
            "request_id": request_id,
            "suggestion": "Check model access, AWS credentials and MCP server connectivity",
        }


if __name__ == "__main__":
    endpoint = os.getenv("AWS_ENDPOINT_URL")
    print("Starting AWS DevOps Agent on the AgentCore runtime")
    print(f"  Model: {config.model.model_id} ({config.model_provider})")
    print(f"  Tools: {len(TOOLS)}")
    print(f"  AWS:   {endpoint + ' (local emulator, not real AWS)' if endpoint else 'real AWS, region ' + env_config.aws_region}")
    print(f"  HTTP:  {env_config.host}:{env_config.port}  POST /invocations  GET /ping")
    app.run(port=env_config.port, host=env_config.host)
