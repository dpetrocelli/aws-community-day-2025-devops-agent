# AWS DevOps Agent - Amazon Bedrock AgentCore Runtime image
#
# Build from the repository root (make agentcore-build does this):
#   docker buildx build --platform linux/arm64 -f deployment/bedrock/Dockerfile -t aws-devops-agent:latest --load .
#
# AgentCore Runtime contract: linux/arm64, 0.0.0.0:8080, POST /invocations, GET /ping.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# git: GitHub tools. uv/uvx: launches the AWS MCP servers (awslabs.*) on demand.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && apt-get clean && find /var/lib/apt/lists -mindepth 1 -delete \
    && pip install uv

COPY requirements_production.txt /app/requirements.txt
# EXTRA_PIP: additional packages. "ollama" is the client for MODEL_PROVIDER=ollama
# (local testing). Build with --build-arg EXTRA_PIP="" for a Bedrock-only image.
ARG EXTRA_PIP="ollama>=0.4.8"
RUN pip install -r requirements.txt ${EXTRA_PIP}

COPY src /app/src
COPY deployment/bedrock/app.py /app/app.py

ENV PYTHONPATH=/app/src \
    HOST=0.0.0.0 \
    PORT=8080

# Non-root user; /app stays writable for generated reports
RUN useradd -m -u 1000 agent && chown -R agent:agent /app
USER agent

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/ping', timeout=3)" || exit 1

CMD ["python", "app.py"]
