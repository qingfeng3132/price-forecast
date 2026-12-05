# -*- coding: utf-8 -*-
"""
预测台账回放：生成「历史某天对未来 7 天的预测」，用于事后核算准确度

为什么需要回放：
    forecast 表每次运行都会被清空重写，只保留"当前这次的预测"，
    所以系统跑起来之前没有任何历史预测可供对比，答辩时无法回答
    「上线以来到底准不准」。

    这个脚本用回放的方式补出过去 N 个交易日的预测记录：
    对每个回放日，只喂它**当时能看到的数据**训练最优模型，预测未来 7 天，
    再和真实值对照。等价于"如果系统当时就在跑，它会给出什么预测"。

用法：
    python backfill_history.py              # 默认回放 14 个交易日
    python backfill_history.py --days 30    # 回放 30 个交易日
"""
import os
import sys

import numpy as np

os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import forecast_models as fm                              # noqa: E402
from forecast_arima import get_conn, load_price_series_with_exog  # noqa: E402

HORIZON = 7
MIN_TRAIN = 200


def get_goods(conn):
    with conn.cursor() as cur:
        cur.execute(
            """SELECT id, goods_name FROM goods
               WHERE category_id = (SELECT id FROM goods_category WHERE category_code='FUTURES')
               ORDER BY id"""
        )
        return cur.fetchall()


def get_best_model(conn, goods_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT model_name FROM model_eval WHERE goods_id=%s AND is_best=1 LIMIT 1",
            (goods_id,),
        )
        row = cur.fetchone()
    if row and row[0] in fm.MODEL_REGISTRY:
        return row[0]
    return "ARIMA"


def main():
    days = 14
    if "--days" in sys.argv:
        try:
            days = int(sys.argv[sys.argv.index("--days") + 1])
        except (IndexError, ValueError):
            pass

    conn = get_conn()
    total = 0
    try:
        goods = get_goods(conn)
        print(f"回放 {days} 个交易日 × {len(goods)} 个品种，预测步长 {HORIZON}\n")
        for gid, name in goods:
            series, exog = load_price_series_with_exog(gid)
            if series is None or len(series) < MIN_TRAIN + days + 1:
                print(f"  [跳过] {name}：数据不足")
                continue

            best = get_best_model(conn, gid)
            models = [best] if best == "Naive_last" else [best, "Naive_last"]
            n = len(series)
            cnt = 0

            for k in range(days, 0, -1):
                cut = n - k
                if cut < MIN_TRAIN:
                    continue
                train = series.iloc[:cut]
                train_ex = exog.iloc[:cut] if exog is not None else None
                issue_date = series.index[cut - 1].date()

                for m in models:
                    try:
                        preds = np.asarray(
                            fm.MODEL_REGISTRY[m](train, HORIZON, train_ex), dtype=float
                        )
                    except Exception:
                        continue
                    if len(preds) != HORIZON or np.any(~np.isfinite(preds)):
                        continue
                    for h in range(HORIZON):
                        idx = cut + h
                        if idx >= n:
                            break
                        with conn.cursor() as cur:
                            cur.execute(
                                """INSERT INTO forecast_history
                                   (goods_id, model_name, issue_date, target_date, horizon, forecast_price)
                                   VALUES (%s, %s, %s, %s, %s, %s)
                                   ON DUPLICATE KEY UPDATE forecast_price=VALUES(forecast_price)""",
                                (gid, m, issue_date, series.index[idx].date(),
                                 h + 1, float(preds[h])),
                            )
                        cnt += 1
                conn.commit()

            total += cnt
            print(f"  {name:<6} 最优={best:<12} 写入 {cnt} 条")

        # 立即回填基准价与真实值
        from update_actuals import refresh_actuals
        n_base, n_actual = refresh_actuals(conn)
        print(f"\n共写入 {total} 条预测记录，补齐基准价 {n_base} 条，回填真实值 {n_actual} 条")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
