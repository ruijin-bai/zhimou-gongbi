FROM mcr.microsoft.com/devcontainers/python:1-3.11-bookworm

# PostgreSQL runs as vscode in a workspace-owned cluster; no system DB is used.
RUN rm -f /etc/apt/sources.list.d/yarn.list /etc/apt/sources.list.d/yarn.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-15 fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/usr/lib/postgresql/15/bin:${PATH}"
