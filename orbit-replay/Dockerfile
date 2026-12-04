FROM ghcr.io/astral-sh/uv:0.13.9 AS uv

FROM python:3.12-slim-bookworm AS runtime
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
ENV PATH="/opt/venv/bin:${PATH}"

FROM runtime AS agent
RUN uv sync --locked --no-dev --no-editable --extra agent
USER 10001:10001
EXPOSE 8080
CMD ["opentelemetry-instrument", "uvicorn", "orbit_replay.agent.runtime:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]

FROM runtime AS worker
USER 10001:10001
CMD ["python", "-m", "orbit_replay.cloud.workflow"]

FROM public.ecr.aws/lambda/python:3.12 AS lambda
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock /build/
COPY src /build/src
WORKDIR /build
RUN uv export --locked --no-dev --extra snowflake --no-emit-project --output-file /tmp/requirements.txt \
    && uv pip install --system --target "${LAMBDA_TASK_ROOT}" -r /tmp/requirements.txt \
    && cp -R src/orbit_replay "${LAMBDA_TASK_ROOT}/"
WORKDIR ${LAMBDA_TASK_ROOT}
CMD ["orbit_replay.bootstrap.handler"]
