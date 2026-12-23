FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app
COPY static ./static
RUN mkdir -p /data && useradd --create-home --uid 10001 taskpilot && chown -R taskpilot:taskpilot /data
ENV TASKPILOT_DB_PATH=/data/taskpilot-v2.db
USER taskpilot
EXPOSE 8000
CMD ["sh","-c","exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
FROM base AS test
USER root
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY tests ./tests
ENV TASKPILOT_DB_PATH=/tmp/taskpilot-test.db
USER taskpilot
CMD ["python","-m","pytest","-q","-p","no:cacheprovider"]
FROM base AS runtime
