# -*- coding: utf-8 -*-
"""基差特征 A/B 实验：含基差 vs 不含基差，同一批品种、同样回测窗口"""
import os
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, os.getcwd())

import numpy as np
import pandas as pd
import pymysql

import forecast_models as fm
from forecast_arima import load_price_series_with_exog

STEPS, NWIN = 14, 4
GROUPS_EXT = ("vol", "weather", "idx")
GROUPS_BASIS = ("vol", "weather", "idx", "basis")


def run(series, exog, groups):
    res = []
    for k in range(NWIN):
        end = len(series) - k * STEPS
        if end - STEPS < 200:
            break
        tr, te = series.iloc[:end - STEPS], series.iloc[end - STEPS:end]
        tre = exog.iloc[:end - STEPS] if exog is not None else None
        try:
            pred = fm.predict_xgboost(tr, STEPS, tre, groups, regularize=True)
            _, mape, _ = fm.calc_metrics(te.values, np.asarray(pred, dtype=float))
            if np.isfinite(mape):
                res.append(mape)
        except Exception as e:
            print(f"    跳过：{type(e).__name__}: {e}")
    return float(np.mean(res)) if res else float("nan")


conn = pymysql.connect(host="localhost", user="root", password="Price@2026",
                       database="price_forecast", charset="utf8mb4")
cur = conn.cursor()
cur.execute("""SELECT DISTINCT g.id, g.goods_name FROM external_factor f
               JOIN goods g ON g.id = f.goods_id
               WHERE f.factor_type='basis' ORDER BY g.id""")
goods = cur.fetchall()
cur.execute("SELECT COUNT(*), MIN(factor_date), MAX(factor_date) FROM external_factor WHERE factor_type='basis'")
cnt, d1, d2 = cur.fetchone()
conn.close()

print(f"基差可用：{cnt} 条 / {len(goods)} 个品种，{d1} ~ {d2}\n")
print(f"{'品种':<8}{'不含基差':>10}{'含基差':>10}{'变化':>10}")
print("-" * 40)
rows = []
for gid, name in goods:
    s, ex = load_price_series_with_exog(gid)
    if s is None or len(s) < 300:
        continue
    a = run(s, ex, GROUPS_EXT)
    b = run(s, ex, GROUPS_BASIS)
    delta = (b - a) / a * 100 if a else float("nan")
    rows.append((name, a, b, delta))
    flag = "✓" if b < a else " "
    print(f"{name:<8}{a:>9.2f}%{b:>9.2f}%{delta:>+9.1f}% {flag}")

if rows:
    df = pd.DataFrame(rows, columns=["name", "without", "with", "delta"])
    print("\n" + "-" * 40)
    print(f"平均 MAPE：不含基差 {df['without'].mean():.2f}% / 含基差 {df['with'].mean():.2f}%")
    print(f"含基差更好的品种：{(df['with'] < df['without']).sum()}/{len(df)}")
    print(f"平均相对变化：{df['delta'].mean():+.1f}%")
