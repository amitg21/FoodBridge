FROM python:3.14.11-slim-trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade login.defs passwd \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' login.defs)" ge 1:4.17.5-0+deb13u1 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' passwd)" ge 1:4.17.5-0+deb13u1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir pip==26.3.1 \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip check

COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY app/ ./app/

USER 10001
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:?Railway must assign PORT}\" --workers 1 --limit-concurrency 16 --no-proxy-headers --no-access-log"]
