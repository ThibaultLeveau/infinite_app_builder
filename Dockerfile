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

FROM python:3.13-slim AS runtime
ARG REVISION=development
LABEL org.opencontainers.image.title="DevLoop" \
      org.opencontainers.image.source="https://github.com/ThibaultLeveau/infinite_app_builder" \
      org.opencontainers.image.revision=$REVISION
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DEVLOOP_REVISION=$REVISION DEVLOOP_DOCS_DIR=/app/site
WORKDIR /app
RUN groupadd --gid 10001 devloop && useradd --uid 10001 --gid devloop --no-create-home devloop
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/site /app/site
COPY migrations /app/migrations
COPY alembic.ini /app/alembic.ini
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "devloop.web.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
