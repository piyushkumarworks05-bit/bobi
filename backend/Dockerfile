FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libseccomp2 libharfbuzz0b && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY analyst_engine ./analyst_engine
COPY bobi_totals.py bobi_advisor.py bobi_decisions.py bobi_performance.py bobi_scheduler.py bobi_models.py bobi_consulting.py bobi_reports.py bobi_windows_sql.py bobi_sql.py bobi_studio.py bobi_workbook.py bobi_dashboard.py bobi_sources.py bobi_investigation.py bobi_reviews.py bobi_monitor.py bobi_sql_assist.py start-consulting.sh ./
RUN pip install --no-cache-dir '.[database]' && useradd --uid 10001 --create-home analyst && mkdir /data && chown analyst:analyst /data
ENV ANALYST_DATA_DIR=/data PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=1
USER analyst
EXPOSE 8000
CMD ["sh", "start-consulting.sh"]
