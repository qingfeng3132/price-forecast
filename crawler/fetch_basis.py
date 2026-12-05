# -*- coding: utf-8 -*-
"""
基差数据采集（期货现货价差）

为什么值得单独接一路数据：
    前面几轮已经把「价格自身 + 量仓 + 天气 + 大盘」都用上了，7 天预测误差
    仍贴着随机游走的下限。基差（现货价 - 期货价）是价量之外信息量最强的
    基本面变量之一：基差有均值回归特性，大幅升贴水往往预示期货价格要向
    现货靠拢。

数据源：
    akshare 的 futures_spot_price_previous（底层是生意社）
    返回：商品 / 现货价格 / 主力合约代码 / 主力合约价格 / 主力合约基差

    注意生意社限流严格，本脚本逐日拉取 + 1.5s 间隔 + 连续失败自动停止，
    已入库的日期会跳过，可以重复运行实现断点续传。

存储：
    external_factor 表
      factor_type = 'basis'
      factor_key  = 商品代码（如 C0 / M0）
      value1      = 现货价格
      value2      = 基差率 %  ((现货 - 期货) / 现货 × 100)
      meta        = 主力合约代码

用法：
    python fetch_basis.py                # 拉最近 500 个交易日
    python fetch_basis.py --days 250     # 指定天数
    python fetch_basis.py --dry-run      # 只探测，不写库
"""
import os
import sys
import time

os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import akshare as ak          # noqa: E402
import pymysql                # noqa: E402

DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "Price@2026",
    "database": "price_forecast",
    "charset": "utf8mb4",
}

INTERVAL = 1.5          # 每次请求间隔（秒），生意社限流敏感
MAX_CONSECUTIVE_FAIL = 5

# 生意社的商品名与本项目 goods 表名称不一致的，在这里做映射
NAME_MAP = {
    "生猪": "猪肉",
    "菜籽油OI": "菜油",
    "菜籽粕": "菜粕",
}


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def load_goods(conn):
    """读取期货农产品：name -> (id, code)"""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT id, goods_name, goods_code FROM goods
               WHERE category_id = (SELECT id FROM goods_category WHERE category_code='FUTURES')"""
        )
        return {row[1]: (row[0], row[2]) for row in cur.fetchall()}


def load_trade_days(conn, days):
    """从 price_data 取最近 N 个交易日（所有品种的并集）"""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT DISTINCT p.price_date FROM price_data p
               JOIN goods g ON g.id = p.goods_id
               WHERE g.category_id = (SELECT id FROM goods_category WHERE category_code='FUTURES')
               ORDER BY p.price_date DESC LIMIT %s""",
            (days,),
        )
        return sorted(r[0] for r in cur.fetchall())


def load_done_dates(conn):
    """已经采过的日期，用于断点续传"""
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT factor_date FROM external_factor WHERE factor_type='basis'")
        return {r[0] for r in cur.fetchall()}


def save_rows(conn, rows):
    """rows: [(factor_key, goods_id, date, spot, basis_rate, contract)]"""
    if not rows:
        return 0
    sql = """
        INSERT INTO external_factor
            (factor_type, factor_key, goods_id, factor_date, value1, value2, meta)
        VALUES ('basis', %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            value1=VALUES(value1), value2=VALUES(value2), meta=VALUES(meta)
    """
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()
    return len(rows)


def main():
    days = 500
    if "--days" in sys.argv:
        try:
            days = int(sys.argv[sys.argv.index("--days") + 1])
        except (IndexError, ValueError):
            pass
    dry = "--dry-run" in sys.argv

    conn = get_conn()
    try:
        goods_map = load_goods(conn)
        trade_days = load_trade_days(conn, days)
        done = load_done_dates(conn)
        todo = [d for d in trade_days if d not in done]
        print(f"目标 {len(trade_days)} 个交易日，已采 {len(done)} 个，待采 {len(todo)} 个")
        if dry:
            todo = todo[:3]

        fail_streak = 0
        total = 0
        for i, d in enumerate(todo, 1):
            try:
                df = ak.futures_spot_price_previous(d.strftime("%Y%m%d"))
            except Exception as e:
                fail_streak += 1
                print(f"  [{i}/{len(todo)}] {d} 失败({fail_streak}): {str(e)[:60]}")
                if fail_streak >= MAX_CONSECUTIVE_FAIL:
                    print("\n连续失败过多，疑似被限流，已保存进度后退出。稍后重跑可续传。")
                    break
                time.sleep(5)
                continue

            fail_streak = 0
            if df is None or getattr(df, "empty", True) or "商品" not in df.columns:
                # 非交易日或源数据缺失，跳过
                time.sleep(INTERVAL)
                continue

            rows = []
            for _, r in df.iterrows():
                name = str(r["商品"]).strip()
                name = NAME_MAP.get(name, name)
                if name not in goods_map:
                    continue
                try:
                    spot = float(r["现货价格"])
                    fut = float(r["主力合约价格"])
                except (TypeError, ValueError):
                    continue
                if not (spot > 0 and fut > 0):
                    continue
                gid, code = goods_map[name]
                basis_rate = round((spot - fut) / spot * 100, 6)
                rows.append((code, gid, d, round(spot, 4), basis_rate,
                             str(r.get("主力合约代码", ""))[:32]))

            if dry:
                if i <= 2:
                    print(f"  [dry-run] {d} 命中 {len(rows)} 个品种")
            else:
                total += save_rows(conn, rows)
            if i % 20 == 0 or i == len(todo):
                print(f"  [{i}/{len(todo)}] {d} 累计写入 {total} 条")
            time.sleep(INTERVAL)

        print(f"\n完成，本次写入 {total} 条基差记录")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
