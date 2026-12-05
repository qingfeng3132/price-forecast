# Agent 对话服务镜像（Python 3.13）
# 构建：docker build -t price-forecast-agent ./agent

FROM python:3.13-slim

ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./

EXPOSE 8002
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8002/health || exit 1

# DeepSeek key 等敏感信息一律由运行时环境变量注入，镜像内不落盘
ENV HOST=0.0.0.0 PORT=8002
CMD ["python", "server.py"]
