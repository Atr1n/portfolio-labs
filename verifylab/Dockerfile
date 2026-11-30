FROM node:24-bookworm-slim AS web-build
WORKDIR /build
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS model-build
WORKDIR /build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 OMP_NUM_THREADS=1
COPY api/requirements.txt runtime-requirements.txt
COPY tools/requirements.txt export-requirements.txt
RUN pip install --no-cache-dir -r runtime-requirements.txt -r export-requirements.txt \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.10.0
COPY api/app/ api/app/
COPY tools/ tools/
RUN python -m tools.models --models /models

FROM python:3.12-slim-bookworm
WORKDIR /srv/verifylab
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VERIFYLAB_DB=/data/cases.sqlite
COPY api/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 verifylab \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin verifylab \
    && install -d -o verifylab -g verifylab /data
COPY api/app/ api/app/
COPY --from=model-build --chown=10001:10001 /models/*.onnx /models/*-license.txt models/
COPY --from=web-build /build/dist/ web/dist/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "api.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
