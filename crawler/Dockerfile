# 爬虫 / 预测 / 实时服务镜像（Python 3.9）
# 运行入口默认是实时预测服务（8001）；批处理任务用 docker compose run 指定命令
# 构建：docker build -t price-forecast-crawler ./crawler

FROM python:3.9-slim

ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/

# libgomp1 是 xgboost 的运行时依赖；curl 供健康检查使用
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./

# 部分脚本会把对照结果/日志写到 logs/，先建好目录避免运行期报错
RUN mkdir -p /app/logs

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8001/health || exit 1

# 监听地址与端口由环境变量控制（见 realtime_service.py 末尾）
ENV HOST=0.0.0.0 PORT=8001
CMD ["python", "realtime_service.py"]
