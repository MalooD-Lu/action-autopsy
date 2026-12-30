FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY actionautopsy ./actionautopsy
COPY scripts ./scripts
COPY pyproject.toml README.md ./

# Default command: API. The compose file overrides this for the dashboard.
EXPOSE 8000
CMD ["uvicorn", "actionautopsy.api:app", "--host", "0.0.0.0", "--port", "8000"]
