FROM node:22-bookworm-slim AS codex-build
RUN npm install --global @openai/codex@0.155.0

FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-install-project
COPY src ./src
COPY docs ./docs
COPY docs_theme ./docs_theme
COPY mkdocs.yml ./
RUN uv sync --locked --no-editable && uv run --locked --no-sync mkdocs build --strict \
    && uv sync --locked --no-dev --no-editable

# Keep the large pinned Codex runtime independent of application revisions.
FROM python:3.13-slim AS runtime-base
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DEVLOOP_DOCS_DIR=/app/site
WORKDIR /app
RUN groupadd --gid 10001 devloop && useradd --uid 10001 --gid devloop --no-create-home devloop \
    && mkdir -p /var/lib/devloop-github && chown 10001:10001 /var/lib/devloop-github \
    && chmod 700 /var/lib/devloop-github
USER 10001:10001

FROM runtime-base AS connector-tools
USER root
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /var/lib/devloop-connections \
    && chown 10001:10001 /var/lib/devloop-connections \
    && chmod 700 /var/lib/devloop-connections
COPY --from=codex-build /usr/local/bin/node /usr/local/bin/node
COPY --from=codex-build /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex
USER 10001:10001

FROM runtime-base AS runtime
ARG REVISION=development
LABEL org.opencontainers.image.title="DevLoop" \
      org.opencontainers.image.source="https://github.com/ThibaultLeveau/infinite_app_builder" \
      org.opencontainers.image.revision=$REVISION
ENV DEVLOOP_REVISION=$REVISION
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/site /app/site
COPY migrations /app/migrations
COPY alembic.ini /app/alembic.ini
EXPOSE 8000
CMD ["uvicorn", "devloop.web.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]

FROM connector-tools AS connector
ARG REVISION=development
LABEL org.opencontainers.image.title="DevLoop connections" \
      org.opencontainers.image.source="https://github.com/ThibaultLeveau/infinite_app_builder" \
      org.opencontainers.image.revision=$REVISION
ENV DEVLOOP_REVISION=$REVISION
COPY --from=runtime /app /app
CMD ["python", "-m", "devloop.connector"]

FROM runtime AS web
