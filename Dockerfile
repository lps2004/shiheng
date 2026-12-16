FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
RUN pip install --upgrade pip && pip install ".[api]"

COPY alembic.ini ./
COPY alembic ./alembic
COPY data ./data

RUN useradd --create-home --uid 10001 app
USER app

ENV SHIHENG_CATALOG_DIR=/app/data/fixtures \
    SHIHENG_CANTEEN_DIR=/app/data/canteen \
    SHIHENG_GUIDELINE_DIR=/app/data/guidelines \
    SHIHENG_AUTO_CREATE_TABLES=false

EXPOSE 8000

CMD ["uvicorn", "shiheng.api.main:app", "--host", "0.0.0.0", "--port", "8000"]