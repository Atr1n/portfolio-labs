FROM node:22-bookworm-slim AS frontend
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 STATIC_DIRECTORY=/app/static
WORKDIR /app
COPY api/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY api/liveops/ ./liveops/
COPY --from=frontend /web/dist/ ./static/
USER 10001
CMD ["python", "-m", "uvicorn", "liveops.main:from_env", "--factory", "--host", "0.0.0.0"]
