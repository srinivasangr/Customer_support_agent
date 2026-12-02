FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY data ./data
COPY scripts ./scripts

ENV PATH="/srv/.venv/bin:$PATH"
RUN useradd --create-home shopnest && chown -R shopnest /srv
USER shopnest

EXPOSE 8000
# The demo starts from the same data on every start.
CMD ["sh", "-c", "python -m scripts.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
