# -*- coding: utf-8 -*-
"""
预测 vs 实际 对照脚本（答辩/组会演示用）

思路：
    模拟"上周做的预测"——把最近 N 天数据当作未知，
    只用更早的数据训练该商品的「回测最优模型」，预测这 N 天，
    再和真实值逐日对照。

    比单看一个 MAPE 数字更有说服力：能直观看到第 1 天准、第 7 天开始飘。

用法：
    python predict_vs_actual.py                 # 全部期货农产品，逐日对照 + 汇总
    python predict_vs_actual.py --goods 4       # 只看某个商品（详细逐日表）
    python predict_vs_actual.py --days 7        # 对照天数（默认 7）
    python predict_vs_actual.py --csv           # 额外导出 CSV 到 logs/

输出指标：
    MAE / MAPE / 区间命中率（真实值落入 95% 置信区间的比例）
"""
import os
import sys

import numpy as np
import pandas as pd

os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import forecast_models as fm                      # noqa: E402
from forecast_arima import get_conn, load_price_series_with_exog  # noqa: E402


def get_best_model(goods_id):
    """读 model_eval 里该商品的最优模型；没有则回退 ARIMA"""
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT model_name FROM model_eval WHERE goods_id=%s AND is_best=1 LIMIT 1",
                    (goods_id,),
                )
                row = cur.fetchone()
        if row and row[0] in fm.MODEL_REGISTRY:
            return row[0]
    except Exception:
        pass
    return "ARIMA"


def compare_one(goods_id, days=7):
    """
    对单个商品做「上一段预测 vs 实际」对照
    返回 dict（含逐日明细），数据不足返回 None
    """
    series, exog = load_price_series_with_exog(goods_id)
    if series is None or len(series) < days + 40:
        return None

    train = series.iloc[:-days]
    test = series.iloc[-days:]
    train_exog = exog.iloc[:-days] if exog is not None else None

    model_name = get_best_model(goods_id)
    try:
        preds, lowers, uppers, _meta = fm.predict_with_interval(
            model_name, train, days, exog=train_exog
        )
    except Exception:
        model_name = "ARIMA"
        preds, lowers, uppers, _meta = fm.predict_with_interval("ARIMA", train, days)

    rows = []
    hit = 0
    for i in range(days):
        actual = float(test.values[i])
        pred = float(preds[i])
        lo, hi = float(lowers[i]), float(uppers[i])
        inside = lo <= actual <= hi
        hit += 1 if inside else 0
        rows.append({
            "date": test.index[i].date().isoformat(),
            "actual": round(actual, 2),
            "pred": round(pred, 2),
            "err": round(pred - actual, 2),
            "err_pct": round((pred - actual) / actual * 100, 2) if actual else None,
            "lower": round(lo, 2),
            "upper": round(hi, 2),
            "inside": inside,
        })

    mae, mape, rmse = fm.calc_metrics(test.values, preds)
    return {
        "goods_id": goods_id,
        "model": model_name,
        "rows": rows,
        "mae": mae,
        "mape": mape,
        "rmse": rmse,
        "hit_rate": hit / days,
    }


def main():
    args = sys.argv[1:]
    days = 7
    only_gid = None
    export_csv = "--csv" in args
    if "--days" in args:
        days = int(args[args.index("--days") + 1])
    if "--goods" in args:
        only_gid = int(args[args.index("--goods") + 1])

    # 取期货农产品商品列表（可附带商品名）
    sql = """
        SELECT id, goods_name FROM goods
        WHERE category_id = (SELECT id FROM goods_category WHERE category_code='FUTURES')
        ORDER BY id
    """
    with get_conn() as conn:
        goods = pd.read_sql(sql, conn)
    if only_gid is not None:
        goods = goods[goods["id"] == only_gid]

    if goods.empty:
        print("没有可对照的商品")
        return

    print("=" * 78)
    print(f"预测 vs 实际 对照报告（模拟「{days} 天前做的预测」，用当日最优模型）")
    print("=" * 78)

    all_rows = []
    summary = []
    for _, g in goods.iterrows():
        gid, name = int(g["id"]), g["goods_name"]
        r = compare_one(gid, days)
        if r is None:
            print(f"\n{name}: 数据不足，跳过")
            continue
        summary.append({"name": name, "model": r["model"], "mape": r["mape"],
                        "mae": r["mae"], "hit": r["hit_rate"]})
        for row in r["rows"]:
            all_rows.append({"goods": name, **row})

        # 单商品时打印逐日明细
        if only_gid is not None:
            print(f"\n【{name}】最优模型：{r['model']}")
            print(f"{'日期':<12}{'实际':>10}{'预测':>10}{'误差':>10}{'误差%':>9}   95%区间")
            for row in r["rows"]:
                flag = "✓" if row["inside"] else "✗"
                print(f"{row['date']:<12}{row['actual']:>10.2f}{row['pred']:>10.2f}"
                      f"{row['err']:>+10.2f}{row['err_pct']:>+8.2f}%   "
                      f"[{row['lower']:.2f}, {row['upper']:.2f}] {flag}")
            print(f"  → MAPE={r['mape']:.2f}%  MAE={r['mae']:.2f}  区间命中率={r['hit_rate']*100:.0f}%")

    # 汇总表
    if summary:
        summary.sort(key=lambda x: x["mape"])
        print("\n" + "=" * 78)
        print("汇总（按 MAPE 升序，越小越准）")
        print("=" * 78)
        print(f"{'品种':<9}{'最优模型':<13}{'MAPE':>9}{'MAE':>10}{'区间命中率':>11}  评级")
        for s in summary:
            grade = "优秀" if s["mape"] < 3 else "良好" if s["mape"] < 5 else "一般" if s["mape"] < 10 else "较差"
            print(f"{s['name']:<9}{s['model']:<13}{s['mape']:>8.2f}%{s['mae']:>10.2f}"
                  f"{s['hit']*100:>10.0f}%  {grade}")
        avg_mape = float(np.mean([s["mape"] for s in summary]))
        avg_hit = float(np.mean([s["hit"] for s in summary]))
        print(f"\n总体：平均 MAPE={avg_mape:.2f}%  平均区间命中率={avg_hit*100:.0f}%（理论 95%）")

    # 导出 CSV
    if export_csv and all_rows:
        out = os.path.join("logs", "predict_vs_actual.csv")
        pd.DataFrame(all_rows).to_csv(out, index=False, encoding="utf-8-sig")
        print(f"\n明细已导出：{out}")


if __name__ == "__main__":
    main()
