# Python 3.12 + Debian bookworm: curl-cffi wheels target glibc here reliably.
FROM python:3.12-slim-bookworm

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

ENV ECI_BIND_HOST=0.0.0.0 \
    SKIP_BROWSER=1

EXPOSE 8765

CMD ["python", "run.py"]
