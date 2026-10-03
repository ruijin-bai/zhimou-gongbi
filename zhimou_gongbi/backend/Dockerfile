FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目代码
COPY . .

# 生产启动脚本行尾加固（阶段 6 事故修复）：
# Windows 检出/构建时若被转成 CRLF，shebang 会变成 `#!/bin/sh\r` →
# `exec /app/entrypoint.prod.sh: no such file or directory`，容器永远 unhealthy。
# 这里显式去掉 \r 并赋可执行位，使镜像不依赖宿主机的 core.autocrlf 设置。
RUN sed -i 's/\r$//' /app/entrypoint.prod.sh && chmod +x /app/entrypoint.prod.sh

# 创建上传目录
RUN mkdir -p /app/uploads

# F-16：以非 root 用户运行，降低容器逃逸影响面
RUN useradd --create-home --shell /bin/sh appuser \
    && chown -R appuser:appuser /app
USER appuser

# 暴露端口
EXPOSE 8000

# 启动命令：先执行 Alembic 迁移 + 种子数据，再启动 Uvicorn
# 注意：seed.py 现默认不创建弱口令演示账号；如需初始化管理员，请注入 INITIAL_ADMIN_PASSWORD 环境变量。
CMD ["sh", "-c", "alembic upgrade head && python seed.py && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips=*"]
