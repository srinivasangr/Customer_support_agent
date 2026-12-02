FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
# AWS Lambda Web Adapter: on Lambda it passes requests (and streamed responses) to the app below.
# Anywhere else (docker run, ECS) it does nothing.
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.0.0 /lambda-adapter /opt/extensions/lambda-adapter

WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY data ./data
COPY scripts ./scripts

ENV PATH="/srv/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 \
    AWS_LWA_PORT=8000 \
    AWS_LWA_READINESS_CHECK_PATH=/api/health \
    AWS_LWA_INVOKE_MODE=response_stream

RUN useradd --create-home shopnest && chown -R shopnest /srv
USER shopnest

EXPOSE 8000
# Set SEED_IF_EMPTY=true to create the demo data on the first start of an empty database.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
