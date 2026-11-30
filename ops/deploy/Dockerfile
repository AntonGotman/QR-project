FROM mysql:8.4.13 AS database
COPY --chmod=644 ops/deploy/mysql-init.sql /docker-entrypoint-initdb.d/10-test-grant.sql

FROM python:3.12.12-slim-bookworm AS web

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc pkg-config default-libmysqlclient-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/qrtrail
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/

CMD ["sh", "-c", "python app/manage.py migrate --noinput && exec python app/manage.py runserver 0.0.0.0:8021 --noreload"]
