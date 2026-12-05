# -*- coding: utf-8 -*-
"""
价格监控模块（第 8 周重构：阈值自适应）

改动说明（为什么改）：
    旧版本只看「月度变化率」，且所有品种统一 10% 阈值。但实测各品种日均
    波动只有 0.4%~1.2%，一个月累计约 3%，10% 相当于 3 倍标准差，导致
    21 个品种跑几个月只触发过 2 条告警，告警模块形同虚设。

现在的判定规则（两道）：
    1) 单日异动：单日涨跌幅超过 max(3σ, 4%)。抓「一天之内突然崩/爆」的情况，
       红枣 2025-07-02 单日 +13.9% 这类事件能被立刻捕获。
    2) 5 日趋势：5 个交易日累计涨跌幅超过 alert_threshold 表里的自适应阈值
       （由 init_thresholds.py 按各品种波动率算好，约 2.5%~8.3%）。
       抓「连续几天阴跌/连涨」的慢变量。

防抖：
    - price_alert 唯一约束 (goods_id, alert_type, alert_date) 保证同一天同方向只有一条
    - 同品种同方向有 5 个自然日冷却期，避免一次事件连续报好几天刷屏
"""
import os

import numpy as np
import pymysql

from forecast_arima import load_price_series_with_exog
import notifier  # noqa: E402  告警通知模块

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

# 阈值表里没有该品种配置时的兜底值（%）
DEFAULT_THRESHOLD = 5.0
# 同品种同方向的冷却天数
COOLDOWN_DAYS = 5
# 单日异动：至少 4%，或 3 倍日波动，取较大者
DAY_ALERT_MIN = 4.0
DAY_ALERT_SIGMA = 3.0
# 5 日趋势的观察窗口
TREND_WINDOW = 5


def get_monitor_goods(conn):
    """动态读取"期货农产品"分类下的所有商品 id"""
    sql = """
        SELECT id FROM goods
        WHERE category_id = (SELECT id FROM goods_category WHERE category_code='FUTURES')
        ORDER BY id
    """
    with conn.cursor() as cur:
        cur.execute(sql)
        return [row[0] for row in cur.fetchall()]


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def get_thresholds(conn, goods_id):
    """读取某商品的上涨/下跌阈值，未配置则用兜底 5%"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT up_threshold, down_threshold FROM alert_threshold WHERE goods_id=%s",
            (goods_id,),
        )
        row = cur.fetchone()
    if row is None:
        return DEFAULT_THRESHOLD, DEFAULT_THRESHOLD
    return float(row[0]), float(row[1])


def _last_alert_date(conn, goods_id, alert_type):
    """查该商品该方向最近一次告警日期，用于冷却判定"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT MAX(alert_date) FROM price_alert WHERE goods_id=%s AND alert_type=%s",
            (goods_id, alert_type),
        )
        return cur.fetchone()[0]


def check_and_alert(conn, goods_id, goods_name=""):
    """
    检查某商品是否触发告警
    返回 (实际写入条数, 详情列表[(类型, 幅度, 阈值, 周期)])
    """
    series, _ = load_price_series_with_exog(goods_id)
    if series is None or len(series) < max(30, TREND_WINDOW + 2):
        return 0, []

    ret = series.pct_change().dropna()
    # 用最近一年日收益率估波动率；不足一年就用全部
    sigma = float(ret.tail(250).std(ddof=1))
    if not np.isfinite(sigma) or sigma <= 0:
        return 0, []

    latest_date = series.index[-1].date()
    day_chg = float(ret.iloc[-1]) * 100
    base = float(series.iloc[-1 - TREND_WINDOW])
    chg_trend = (float(series.iloc[-1]) / base - 1.0) * 100 if base else 0.0

    up_th, down_th = get_thresholds(conn, goods_id)
    day_th = max(DAY_ALERT_SIGMA * sigma * 100, DAY_ALERT_MIN)

    # 收集候选触发，同一方向只保留级别更高的一条（单日优先于 5 日）
    candidates = {}
    if abs(day_chg) >= day_th:
        candidates["上涨" if day_chg > 0 else "下跌"] = (day_chg, round(day_th, 2), "单日")
    if chg_trend > up_th:
        candidates.setdefault("上涨", (chg_trend, up_th, "5日"))
    elif chg_trend < -down_th:
        candidates.setdefault("下跌", (chg_trend, down_th, "5日"))

    written = 0
    details = []
    for alert_type, (chg, th, level) in candidates.items():
        # 冷却：同方向近期报过就跳过，避免一次事件连续刷屏
        last = _last_alert_date(conn, goods_id, alert_type)
        if last is not None and (latest_date - last).days < COOLDOWN_DAYS:
            continue

        sql = """
            INSERT IGNORE INTO price_alert
                (goods_id, alert_type, change_rate, threshold, alert_level,
                 alert_status, notify_channel, notify_status, alert_date)
            VALUES (%s, %s, %s, %s, %s, '未处理', '站内消息', '待发送', %s)
        """
        with conn.cursor() as cur:
            cur.execute(sql, (goods_id, alert_type, chg, th, level, latest_date))
        conn.commit()
        written += 1
        details.append((alert_type, chg, th, level))

        # 查出记录 id 用于通知
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT id FROM price_alert WHERE goods_id=%s AND alert_type=%s AND alert_date=%s",
                (goods_id, alert_type, latest_date),
            )
            row = cur.fetchone()
        if row is None:
            continue

        notifier.dispatch({
            "id": row["id"],
            "goods_id": goods_id,
            "goods_name": goods_name or f"商品{goods_id}",
            "alert_type": alert_type,
            "change_rate": chg,
            "threshold": th,
            "alert_level": level,
        })

    return written, details


def main():
    conn = get_conn()
    try:
        print("=== 价格监控巡检（阈值自适应）===")
        monitor_goods = get_monitor_goods(conn)
        print(f"监控品种数：{len(monitor_goods)}")
        total = 0
        for gid in monitor_goods:
            with conn.cursor() as cur:
                cur.execute("SELECT goods_name FROM goods WHERE id=%s", (gid,))
                name = cur.fetchone()[0]

            n, details = check_and_alert(conn, gid, name)
            total += n
            series, _ = load_price_series_with_exog(gid)
            if series is None or len(series) < TREND_WINDOW + 2:
                print(f"  [跳过] {name}：数据不足")
                continue
            chg = (float(series.iloc[-1]) / float(series.iloc[-1 - TREND_WINDOW]) - 1) * 100
            if n > 0:
                for alert_type, chg_val, th, level in details:
                    print(f"  [告警] {name}(id={gid})：{level} {chg_val:+.2f}%，"
                          f"触发{alert_type}（阈值 {th}%）")
            else:
                print(f"  [正常] {name}(id={gid})：5 日变化 {chg:+.2f}%，未超阈值")
        print(f"\n本次新增告警 {total} 条")
    finally:
        conn.close()
    print("监控完成！")


if __name__ == "__main__":
    main()
