# -*- coding: utf-8 -*-
"""
第三周 · 历史数据补全脚本
数据源：东方财富期货行情（通过 akshare 封装）
品种：25 个农产品期货主力连续品种（动态从 futures_catalog 获取）
流程：akshare 拉日K -> 清洗(取收盘价/算涨跌幅) -> 直接连 MySQL 批量入库
"""
import os
import sys
import datetime

import pymysql
import numpy as np
import pandas as pd

# ① 禁用系统代理，避免本机代理干扰网络请求
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import akshare as ak  # noqa: E402  (必须在设置 NO_PROXY 之后导入)

from futures_catalog import get_catalog, AGRICULTURE, SYMBOL_TO_EXISTING_GOODS  # noqa: E402

# ② 数据库连接配置（与后端 application.yml 保持一致）
DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "Price@2026",
    "database": "price_forecast",
    "charset": "utf8mb4",
}

# ③ 品种映射：从 futures_catalog 动态获取农产品期货品种 -> goods_id
#    不再写死，而是：
#      a. 用 futures_catalog 拿到 25 个农产品品种的 symbol
#      b. 结合 symbol->goods_code 映射 + goods 表查询，得到 symbol -> goods_id
# 拉到尽可能早：各品种自然从其上市首日开始（生猪 2021、红枣 2019、苹果 2017、原木 2024）
# 新浪接口实测单品种 0.2~0.6 秒，全量重拉成本很低
START_DATE = "20100101"


def get_end_date():
    """动态计算结束日期 = 今天（保证每次运行都拉到最新数据）"""
    return datetime.date.today().strftime("%Y%m%d")

# 价格单位：期货统一为 元/吨
PRICE_UNIT = "元/吨"


def get_conn():
    """建立数据库连接"""
    return pymysql.connect(**DB_CONFIG)


def goods_code_to_id(conn, goods_code):
    """根据 goods_code 查 goods.id"""
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM goods WHERE goods_code=%s", (goods_code,))
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"goods 表里找不到 goods_code={goods_code}")
    return row[0]


def get_symbol_goods_map(conn):
    """
    动态构建 symbol -> goods_id 映射
    数据源：25 个农产品期货品种（futures_catalog）
    对每个 symbol：
      - 能对上的（SYMBOL_TO_EXISTING_GOODS）-> 用现有 goods_code 查 id
      - 其余 -> goods_code 就是 symbol 本身，直接查 id
    """
    catalog = get_catalog()
    agri = [c for c in catalog if c["category_code"] == AGRICULTURE]
    mapping = {}
    for c in agri:
        symbol = c["symbol"]
        goods_code = SYMBOL_TO_EXISTING_GOODS.get(symbol, symbol)
        goods_id = goods_code_to_id(conn, goods_code)
        mapping[symbol] = goods_id
    return mapping


def fetch_futures_daily(symbol):
    """
    用 akshare 拉某个期货主力连续的日 K
    返回 DataFrame：日期 / 收盘价 / 涨跌幅
    end_date 动态取今天，保证每次运行都拉到最新交易日数据
    """
    df = ak.futures_main_sina(
        symbol=symbol,
        start_date=START_DATE,
        end_date=get_end_date(),
    )
    # 列名是中文：日期 开盘价 最高价 最低价 收盘价 成交量 持仓量 动态结算价
    df = df.rename(columns={
        "日期": "price_date",
        "收盘价": "close",
        "成交量": "volume",
        "持仓量": "open_interest",
    })
    df["price_date"] = pd.to_datetime(df["price_date"]).dt.date
    # 量仓转为数值（接口返回字符串），异常值置空
    for col in ("volume", "open_interest"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    # 收盘价转数值；<=0 视为无效（早期数据偶有 0 值，会让 pct_change 爆炸）
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df.loc[df["close"] <= 0, "close"] = np.nan
    df["close"] = df["close"].ffill()
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    # 涨跌幅(%) = (今日收盘 - 昨日收盘) / 昨日收盘 * 100
    df["change_rate"] = df["close"].pct_change() * 100
    # 第一条没有昨日，涨跌幅记为 0
    df["change_rate"] = df["change_rate"].fillna(0)
    # 裁剪到 ±50%：DB 列是 DECIMAL(8,4)，早年极端值会溢出；
    # 商品期货单日超过 50% 只可能是数据错误（或换月），裁剪不影响建模
    df["change_rate"] = df["change_rate"].clip(-50, 50)
    return df[["price_date", "close", "change_rate", "volume", "open_interest"]]


def save_to_db(conn, goods_id, df, symbol):
    """
    把某个品种的数据批量写入 price_data 表
    唯一约束 (goods_id, price_date, region) 冲突时更新价格
    region 字段：期货无地区，统一填 '全国'

    用 executemany 批量提交：单品种 4000+ 条时比逐行 execute 快一个数量级
    """
    sql = """
        INSERT INTO price_data
            (goods_id, price, price_unit, region, price_date, change_rate,
             volume, open_interest, source_url)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            price = VALUES(price),
            change_rate = VALUES(change_rate),
            volume = VALUES(volume),
            open_interest = VALUES(open_interest)
    """
    source_url = f"https://finance.sina.com.cn/futures/quotes/{symbol}.shtml"
    rows = [
        (
            goods_id,
            float(row["close"]),
            PRICE_UNIT,
            "全国",
            row["price_date"],
            float(row["change_rate"]),
            None if pd.isna(row["volume"]) else int(row["volume"]),
            None if pd.isna(row["open_interest"]) else int(row["open_interest"]),
            source_url,
        )
        for _, row in df.iterrows()
    ]
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()
    return len(rows)


def main():
    """主流程：动态获取 25 个农产品品种 -> 拉数据 -> 入库"""
    conn = get_conn()
    try:
        # 动态获取 symbol -> goods_id 映射
        symbol_map = get_symbol_goods_map(conn)
        print(f"共 {len(symbol_map)} 个农产品期货品种")

        for idx, (symbol, goods_id) in enumerate(symbol_map.items(), 1):
            print(f"\n=== [{idx}/{len(symbol_map)}] 处理品种 {symbol} (goods_id={goods_id}) ===")
            try:
                # 拉历史日 K
                df = fetch_futures_daily(symbol)
                print(f"  拉取到 {len(df)} 条日 K 数据，日期范围 {df['price_date'].min()} ~ {df['price_date'].max()}")

                # 入库
                n = save_to_db(conn, goods_id, df, symbol)
                print(f"  已入库/更新 {n} 条")
            except Exception as e:
                print(f"  [跳过] 该品种拉取失败: {type(e).__name__}: {e}")
    finally:
        conn.close()
    print("\n全部完成！")


if __name__ == "__main__":
    main()
