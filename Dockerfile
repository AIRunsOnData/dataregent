FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home --uid 10001 dataregent

USER dataregent
WORKDIR /home/dataregent
ENV DATAREGENT_ACTIVITY_DB=/home/dataregent/dataregent_activity.db

# MCP talks over stdio: run with `docker run -i`.
ENTRYPOINT ["dataregent"]
