FROM python:3.11-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
ARG UV_GROUP=""
RUN uv sync --frozen --no-dev $UV_GROUP
COPY app app
COPY alembic alembic
COPY alembic.ini .
ENV PATH="/app/.venv/bin:$PATH"
CMD ["sh","-c","alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --no-access-log --ws-max-size 70000 --ws-max-queue 8"]
