FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.4 /uv /usr/local/bin/uv

WORKDIR /workspace/api
ENV UV_LINK_MODE=copy TZ=Asia/Seoul
COPY api/pyproject.toml api/uv.lock ./
COPY ai/pyproject.toml /workspace/ai/
COPY ai/inbody_ai /workspace/ai/inbody_ai
RUN uv sync --locked --no-dev --no-install-project

COPY api/app ./app
COPY api/migrations ./migrations
COPY scripts /workspace/scripts
RUN uv sync --locked --no-dev

CMD ["sh", "-c", ".venv/bin/python -m app.cli init-db && exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000"]
