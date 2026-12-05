# -*- coding: utf-8 -*-
"""
预测台账回填：把已到期的预测与真实价格对上，算出实际误差

forecast_history 里存的是「某天对某天的预测」，target_date 一过，
就能拿真实收盘价算出绝对百分比误差（APE）。

daily_job 每天跑完后调用 refresh_actuals(conn)，把新到期的记录补上。

也可单独执行：
    python update_actuals.py
"""
import os

import pymysql

os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "Price@2026",
    "database": "price_forecast",
    "charset": "utf8mb4",
}

# 只认「元/吨」这一主单位，避免历史上混入的现货报价（元/公斤）污染实际值
SQL_BASE_PRICE = """
    UPDATE forecast_history fh
    JOIN (
        SELECT goods_id, price_date, AVG(price) AS price
        FROM price_data
        WHERE price_unit = '元/吨'
        GROUP BY goods_id, price_date
    ) b ON b.goods_id = fh.goods_id AND b.price_date = fh.issue_date
    SET fh.base_price = b.price
    WHERE fh.base_price IS NULL
"""

SQL_REFRESH = """
    UPDATE forecast_history fh
    JOIN (
        SELECT goods_id, price_date, AVG(price) AS price
        FROM price_data
        WHERE price_unit = '元/吨'
        GROUP BY goods_id, price_date
    ) p ON p.goods_id = fh.goods_id AND p.price_date = fh.target_date
    SET fh.actual_price = p.price,
        fh.ape = ABS(fh.forecast_price - p.price) / p.price * 100
    WHERE fh.actual_price IS NULL
"""


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def refresh_actuals(conn=None):
    """
    1) 补齐「预测时的最新价」（方向命中率要用它做基准）
    2) 把已到期但还没回填真实值的预测补上
    返回 (补齐基准价行数, 回填真实值行数)
    """
    own = conn is None
    if own:
        conn = get_conn()
    try:
        with conn.cursor() as cur:
            n_base = cur.execute(SQL_BASE_PRICE)
            n_actual = cur.execute(SQL_REFRESH)
        conn.commit()
        return n_base, n_actual
    finally:
        if own:
            conn.close()


def main():
    conn = get_conn()
    try:
        n_base, n_actual = refresh_actuals(conn)
        print(f"补齐基准价 {n_base} 条，回填真实值 {n_actual} 条")
        with conn.cursor() as cur:
            cur.execute(
                """SELECT COUNT(*) total,
                          SUM(actual_price IS NOT NULL) filled,
                          ROUND(AVG(ape), 2) avg_ape
                   FROM forecast_history"""
            )
            total, filled, avg = cur.fetchone()
        print(f"台账共 {total} 条，已回填 {filled} 条，平均 APE {avg or 0}%")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
