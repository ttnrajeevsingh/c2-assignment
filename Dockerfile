FROM python:3.12-slim

# uv installs the exact package versions from uv.lock
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv

WORKDIR /app

# 1. Install packages first. This layer is cached until pyproject.toml or uv.lock change.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH"

# 2. Download the reranker model now, so starting the container needs no download
ENV FASTEMBED_CACHE_PATH=/app/models
RUN python -c "from fastembed.rerank.cross_encoder import TextCrossEncoder; TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2')"

# 3. Copy the code and the documents
COPY app ./app
COPY sample_docs ./sample_docs

ENV HOST=0.0.0.0
# Show print() messages in the logs straight away
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "-m", "app.api.server"]
