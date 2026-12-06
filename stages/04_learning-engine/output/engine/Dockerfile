# The learning engine. Build from the workspace root, because the image needs
# stage 02's model files as well as this package:
#
#   docker build -f stages/04_learning-engine/output/engine/Dockerfile -t learning-engine .
#
# docker-compose.yml (one folder up) does this for you.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_NO_CACHE=1

RUN pip install --no-cache-dir uv
WORKDIR /app

# Dependencies first, so that a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-default-groups --group engine

# The data model the engine checks every write against (stage 02).
COPY stages/02_data-model/output/ontology.ttl stages/02_data-model/output/shapes.ttl /model/
COPY stages/02_data-model/output/queries /model/queries
COPY stages/02_data-model/output/fixtures/good /model/fixtures/good

COPY stages/04_learning-engine/output/engine /app/engine

ENV MODEL_DIR=/model \
    PYTHONPATH=/app
RUN useradd --system --no-create-home engine
USER engine
EXPOSE 8000

# One worker: changes to one learner are kept in order by a lock held in this
# process (see README, "What it does not do yet").
# No access log: a request's address holds the learner's id, and deleting a
# learner must leave nothing of them behind, log lines included.
CMD ["/app/.venv/bin/uvicorn", "engine.app:from_environment", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
