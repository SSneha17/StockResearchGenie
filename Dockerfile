# One image for both services (API and UI). Build: docker compose build
FROM python:3.12-slim

# uv, pinned by the image tag, installs exactly what uv.lock says.
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so code changes do not reinstall them (Docker layer cache).
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --locked --no-dev --extra ui --no-install-project

COPY src ./src
COPY prompts ./prompts
COPY evals ./evals
COPY ui ./ui
RUN uv sync --locked --no-dev --extra ui

# Run as a normal user, not root. /data holds the index, paper account and audit log.
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV STOCKAGENT_DATA_DIR=/data HF_HOME=/data/hf

EXPOSE 8000 8501
CMD ["uvicorn", "stockagent.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
