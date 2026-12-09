# syntax=docker/dockerfile:1.7

FROM python:3.12-slim AS python-deps

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --index-url "${PIP_INDEX_URL}" --upgrade pip \
    && pip install --index-url "${PIP_INDEX_URL}" -r requirements.txt

FROM python-deps AS backend

COPY agent_app ./agent_app
COPY frontend/public/announcements.json ./frontend/public/announcements.json

RUN mkdir -p /app/uploads /app/agent_app/artifacts/anomaly_detection \
    /app/agent_app/artifacts/prediction_models

EXPOSE 8000
WORKDIR /app

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

CMD ["sh", "-c", "exec uvicorn agent_app.api:app --host 0.0.0.0 --port 8000 --workers ${API_WORKERS:-1}"]


FROM python:3.12-slim AS bi-backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

COPY bi_app/requirements.txt ./requirements.txt
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --index-url "${PIP_INDEX_URL}" --upgrade pip \
    && pip install --index-url "${PIP_INDEX_URL}" -r requirements.txt

COPY bi_app ./bi_app

EXPOSE 8010

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn bi_app.api:app --host 0.0.0.0 --port 8010 --workers ${BI_API_WORKERS:-1}"]


FROM docker:28-cli AS workspace-docker-cli

FROM python:3.12-slim AS workspace-backend

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
ENV WORKSPACE_CHROMIUM_EXECUTABLE=/usr/bin/chromium-headless-shell
WORKDIR /app

COPY --from=workspace-docker-cli /usr/local/bin/docker /usr/local/bin/docker
ARG DEBIAN_MIRROR=https://deb.debian.org
RUN sed -i "s|http://deb.debian.org|${DEBIAN_MIRROR%/}|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends chromium-headless-shell fonts-wqy-zenhei fonts-noto-color-emoji util-linux \
    && rm -rf /var/lib/apt/lists/*

COPY workspace_app/requirements.txt ./requirements.txt
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --index-url "${PIP_INDEX_URL}" -r requirements.txt
COPY workspace_app ./workspace_app
COPY agent_app/admin ./agent_app/admin

EXPOSE 8020
CMD ["uvicorn", "workspace_app.api:app", "--host", "0.0.0.0", "--port", "8020", "--workers", "1"]


FROM node:24-bookworm-slim AS workspace-sandbox-js

WORKDIR /opt/workspace-js
ARG NPM_REGISTRY=https://registry.npmmirror.com
COPY docker/workspace-sandbox/package.json docker/workspace-sandbox/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund --registry "${NPM_REGISTRY}"


FROM python:3.12-slim AS workspace-sandbox

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY docker/workspace-sandbox/requirements.txt /opt/workspace-sandbox-requirements.txt
RUN pip install --timeout 60 --index-url "${PIP_INDEX_URL}" \
    -r /opt/workspace-sandbox-requirements.txt
RUN DEBIAN_FRONTEND=noninteractive python -m playwright install-deps chromium \
    && rm -rf /var/lib/apt/lists/*
ARG PLAYWRIGHT_DOWNLOAD_HOST
RUN python -m playwright install --only-shell chromium

COPY --from=workspace-sandbox-js /usr/local/bin/node /usr/local/bin/node
COPY --from=workspace-sandbox-js /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
# Let scripts in /workspace resolve the preinstalled packages as ancestor modules.
COPY --from=workspace-sandbox-js /opt/workspace-js/node_modules /node_modules
ENV PATH="/node_modules/.bin:${PATH}"

# Matplotlib discovers the Debian font under /usr/share/fonts in the offline sandbox.
ADD --checksum=sha256:cfed2c29164ff2f133e40ed2046610b172b8618d174840936ac4ec9b6fd668e7 \
    https://ftp.debian.org/debian/pool/main/f/fonts-wqy-zenhei/fonts-wqy-zenhei_0.9.45-8_all.deb /tmp/workspace-cjk.deb
RUN dpkg-deb -x /tmp/workspace-cjk.deb / \
    && rm /tmp/workspace-cjk.deb \
    && printf 'font.family: sans-serif\nfont.sans-serif: WenQuanYi Zen Hei, DejaVu Sans\naxes.unicode_minus: False\n' > /opt/workspace-matplotlibrc
ENV MATPLOTLIBRC=/opt/workspace-matplotlibrc

COPY workspace_app/sandbox_runtime.py /opt/workspace_runtime.py
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && install -d -m 0700 -o 10001 -g 10001 /workspace
USER 10001:10001
CMD ["true"]


FROM node:20-alpine AS frontend-build

WORKDIR /frontend
ARG NPM_REGISTRY=https://registry.npmmirror.com
COPY frontend/package.json frontend/package-lock.json ./
RUN npm config set registry "${NPM_REGISTRY}" \
    && npm config set fetch-retries 5 \
    && npm config set fetch-retry-mintimeout 20000 \
    && npm config set fetch-retry-maxtimeout 120000 \
    && npm config set fetch-timeout 300000 \
    && npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_API_BASE_URL=
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN npm run build


FROM nginx:1.27-alpine AS frontend

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /frontend/dist /usr/share/nginx/html

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q --spider http://localhost/health || exit 1
