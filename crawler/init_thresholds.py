# -*- coding: utf-8 -*-
"""
告警阈值自适应初始化

问题背景：
    早期所有品种统一用 10% 的「月度变化率」阈值，但实测各品种日均波动
    只有 0.4%~1.2%，一个月累计也就 3% 左右，10% 相当于 3 倍标准差，
    结果是 21 个品种跑了几个月只触发过 2 条告警，告警看板几乎是空的。

本脚本做的事：
    1) 用各品种最近一年的日收益率标准差 σ，算出「5 日累计涨跌幅」的
       正常波动幅度 σ×√5；
    2) 阈值取 2.2 倍（约对应 3% 概率的双侧事件），再按上下限裁剪：
       下限 1.5%（太灵敏会天天报警）、上限 15%（超过就失去预警意义）；
    3) 写入 alert_threshold，供 monitor.py 巡检时读取。

用法：
    python init_thresholds.py            # 计算并写入
    python init_thresholds.py --dry-run  # 只打印，不写库
"""
import os
import sys

import numpy as np

os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

from forecast_arima import get_conn, load_price_series_with_exog  # noqa: E402

# 阈值系数：2.2 倍 σ√5 约对应 3% 概率的双侧事件
K_SIGMA = 2.2
WINDOW = 5
MIN_TH, MAX_TH = 1.5, 15.0
# 计算 σ 用的历史长度（交易日）
LOOKBACK = 250


def calc_threshold(series):
    """由价格序列算出 5 日累计涨跌幅的自适应阈值（%）"""
    r = series.pct_change().dropna()
    if len(r) > LOOKBACK:
        r = r.tail(LOOKBACK)
    sigma = float(r.std(ddof=1))
    th = K_SIGMA * sigma * np.sqrt(WINDOW) * 100
    return max(MIN_TH, min(MAX_TH, th)), sigma * 100


def main():
    dry = "--dry-run" in sys.argv
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, goods_name FROM goods
                   WHERE category_id = (SELECT id FROM goods_category WHERE category_code='FUTURES')
                   ORDER BY id"""
            )
            goods = cur.fetchall()

        print(f"{'品种':<8}{'日波动σ%':>10}{'5日阈值%':>10}{'原阈值':>9}")
        print("-" * 40)
        rows = []
        for gid, name in goods:
            series, _ = load_price_series_with_exog(gid)
            if series is None or len(series) < 60:
                print(f"{name:<8}{'数据不足':>10}")
                continue
            th, sigma_pct = calc_threshold(series)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT up_threshold FROM alert_threshold WHERE goods_id=%s", (gid,)
                )
                old = cur.fetchone()
            old_str = f"{float(old[0]):.1f}" if old else "-"
            print(f"{name:<8}{sigma_pct:>10.2f}{th:>10.2f}{old_str:>9}")
            rows.append((gid, round(th, 2), round(th, 2)))

        if dry:
            print("\n[dry-run] 未写入数据库")
            return

        with conn.cursor() as cur:
            for gid, up, down in rows:
                cur.execute(
                    """INSERT INTO alert_threshold (goods_id, up_threshold, down_threshold)
                       VALUES (%s, %s, %s)
                       ON DUPLICATE KEY UPDATE
                         up_threshold=VALUES(up_threshold),
                         down_threshold=VALUES(down_threshold),
                         update_time=CURRENT_TIMESTAMP""",
                    (gid, up, down),
                )
        conn.commit()
        print(f"\n已写入 {len(rows)} 个品种的自适应阈值")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
