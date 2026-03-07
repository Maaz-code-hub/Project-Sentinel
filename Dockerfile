# ═══════════════════════════════════════════════════════════════
# ACM — Autonomous Constellation Manager
# Base: ubuntu:22.04 — Python 3.11 + Node 20 + Nginx
# Exposes ports 8000 (API) and 80 (frontend via Nginx)
# ═══════════════════════════════════════════════════════════════
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# ── System dependencies ──────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 python3.11-dev python3-pip \
    curl gnupg ca-certificates \
    nginx \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

RUN update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/pip pip /usr/bin/pip3 1

# ── Backend ──────────────────────────────────────────────────
WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ .

# ── Frontend build ────────────────────────────────────────────
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install --legacy-peer-deps
COPY frontend/ .
RUN npm run build

# ── Nginx static serving ──────────────────────────────────────
RUN cp -r /app/frontend/dist/* /var/www/html/ && \
    echo 'server { \
      listen 80; \
      root /var/www/html; \
      index index.html; \
      location / { try_files $uri $uri/ /index.html; } \
      location /api { proxy_pass http://127.0.0.1:8000; proxy_set_header Host $host; } \
      location /ws  { proxy_pass http://127.0.0.1:8000; proxy_http_version 1.1; \
                      proxy_set_header Upgrade $http_upgrade; \
                      proxy_set_header Connection "upgrade"; } \
    }' > /etc/nginx/sites-available/default

# ── Start script ──────────────────────────────────────────────
RUN printf '#!/bin/bash\nnginx &\ncd /app/backend && python3 -m uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1\n' \
    > /start.sh && chmod +x /start.sh

WORKDIR /app/backend
EXPOSE 8000
EXPOSE 80

CMD ["/start.sh"]
