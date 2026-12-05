# -*- coding: utf-8 -*-
"""
数据库连接配置（唯一来源）

设计意图：
    所有 crawler 脚本都从这里拿连接参数，不再各自写一份。
    参数支持环境变量覆盖，默认值保持与本机开发环境一致，
    因此本地直接运行脚本时行为不变；容器部署时通过 DB_HOST /
    DB_USER / DB_PASSWORD 等环境变量注入即可，无需改代码。

用法：
    from db_config import DB_CONFIG, get_conn
"""
import os

import pymysql

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", "3306")),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", "Price@2026"),
    "database": os.environ.get("DB_NAME", "price_forecast"),
    "charset": "utf8mb4",
    # 容器内网络抖动时避免直接抛异常，由调用方决定重试策略
    "connect_timeout": int(os.environ.get("DB_CONNECT_TIMEOUT", "10")),
}


def get_conn():
    """新建一条数据库连接（调用方负责关闭）"""
    return pymysql.connect(**DB_CONFIG)
