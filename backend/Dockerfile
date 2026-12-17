FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2 libharfbuzz0b && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY analyst_engine ./analyst_engine
RUN pip install --no-cache-dir . && useradd --uid 10001 --create-home analyst && mkdir /data && chown analyst:analyst /data
ENV ANALYST_DATA_DIR=/data PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=1
USER analyst
EXPOSE 8000
CMD ["uvicorn", "analyst_engine.pilot:create_pilot_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--timeout-graceful-shutdown", "25"]
