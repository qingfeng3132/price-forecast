"""
外部影响因子采集模块
=====================
价格不能只看自己的历史曲线。农产品期货的短期波动还受这些因素影响：

  1. 天气（主产区温度 / 降水）—— 影响产量预期，进而影响价格
  2. 库存（交易所仓单量）      —— 直接反映供需松紧，是基差的先行指标
  3. 股指（上证指数）          —— 反映整体市场风险偏好，商品与股市存在资金联动

数据源（均为免费、无需申请 key）：
  - 天气：Open-Meteo（archive 历史 + forecast 预报，欧洲开源气象服务）
  - 库存：akshare futures_inventory_em（东方财富，交易所仓单）
  - 指数：akshare stock_zh_index_daily（新浪财经）

统一写入 external_factor 表，供模型作为外生特征（exog）使用。

用法：
    python external_factors.py              # 全量采集（21 品种天气+库存 + 指数）
    python external_factors.py --weather    # 只采天气
    python external_factors.py --inventory  # 只采库存
    python external_factors.py --index      # 只采指数
    python external_factors.py --goods 34   # 只采某个商品（天气+库存）
"""

import os
import sys
import time
import datetime
import argparse

# 新浪 / 东财接口走代理会失败，必须在 import 前清掉代理
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import requests
import pandas as pd
import pymysql
import akshare as ak

DB_CONFIG = dict(
    host="localhost",
    port=3306,
    user="root",
    password="Price@2026",
    database="price_forecast",
    charset="utf8mb4",
)

# 天气数据起始日期：与价格数据对齐（价格从 2025-01 开始）
WEATHER_START = "2025-01-01"

# ============================================================
# 品种 → 主产区坐标映射
# 说明：取该品种在国内的核心产区/交割地。进口依赖型品种取主要进口口岸或产地。
# 格式：goods_id -> (说明, 纬度, 经度)
# ============================================================
REGION_MAP = {
    4:  ("河南郑州·生猪主产区",      34.75, 113.62),
    9:  ("河北石家庄·鸡蛋主产区",    38.04, 114.51),
    34: ("吉林长春·玉米主产区",      43.88, 125.32),
    35: ("山东栖霞·苹果主产区",      37.31, 120.83),
    36: ("马来西亚吉隆坡·棕榈油",     3.14, 101.69),
    37: ("上海·进口大豆压榨区",      31.23, 121.47),
    38: ("上海·豆粕主销区",          31.23, 121.47),
    39: ("山东临沂·纤维板产区",      35.10, 118.36),
    40: ("上海·豆油主销区",          31.23, 121.47),
    41: ("黑龙江哈尔滨·国产大豆",    45.80, 126.53),
    42: ("山东潍坊·玉米淀粉产区",    36.71, 119.16),
    43: ("黑龙江佳木斯·粳米产区",    46.80, 130.32),
    44: ("江苏太仓·原木进口港",      31.45, 121.10),
    45: ("湖北武汉·菜油主销区",      30.59, 114.31),
    46: ("加拿大温尼伯·进口菜籽",    49.90, -97.14),
    47: ("湖北武汉·菜粕主销区",      30.59, 114.31),
    50: ("广西南宁·白糖主产区",      22.82, 108.32),
    51: ("新疆乌鲁木齐·棉花主产区",  43.83,  87.62),
    54: ("山东潍坊·棉纱产区",        36.71, 119.16),
    55: ("新疆阿克苏·红枣主产区",    41.17,  80.26),
    56: ("河南南阳·花生主产区",      33.00, 112.53),
}

# 数据库商品名 → akshare 库存接口的品种名（名称不一致的才需要映射）
INVENTORY_NAME_MAP = {
    "猪肉": "生猪",
    "鲜苹果": "苹果",
    "淀粉": "玉米淀粉",
}


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def upsert_factors(rows, conn=None):
    """
    批量写入因子（幂等：同类型+同 key+同日期则更新）
    rows: [(factor_type, factor_key, goods_id, factor_date, value1, value2, meta), ...]
    返回写入条数
    """
    if not rows:
        return 0
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    sql = """
        INSERT INTO external_factor
            (factor_type, factor_key, goods_id, factor_date, value1, value2, meta)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            value1 = VALUES(value1),
            value2 = VALUES(value2),
            meta   = VALUES(meta)
    """
    n = 0
    try:
        with conn.cursor() as cur:
            # 分批写，避免单次 SQL 过大
            for i in range(0, len(rows), 500):
                batch = rows[i:i + 500]
                cur.executemany(sql, batch)
                n += len(batch)
        conn.commit()
    finally:
        if own_conn:
            conn.close()
    return n


# ============================================================
# 一、天气采集（Open-Meteo）
# ============================================================
def _open_meteo(url, lat, lon, params):
    """调用 Open-Meteo，带 3 次重试"""
    base = {
        "latitude": lat,
        "longitude": lon,
        "daily": "temperature_2m_mean,precipitation_sum,temperature_2m_max,temperature_2m_min",
        "timezone": "Asia/Shanghai",
    }
    base.update(params)
    last_err = None
    for attempt in range(3):
        try:
            resp = requests.get(url, params=base, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            if "daily" not in data:
                raise ValueError(f"返回结构异常: {str(data)[:120]}")
            return data["daily"]
        except Exception as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Open-Meteo 请求失败: {last_err}")


def fetch_weather_for_goods(goods_id, conn=None):
    """
    采集某商品主产区的历史天气（均温 / 降水 / 最高 / 最低）
    - 历史段用 archive API（有约 5 天延迟）
    - 最近 92 天用 forecast API 的 past_days 补齐（archive 来不及更新的部分）
    写入 factor_type='weather'，factor_key=f'weather_{goods_id}'
    """
    if goods_id not in REGION_MAP:
        return 0
    region_name, lat, lon = REGION_MAP[goods_id]

    today = datetime.date.today()
    # archive 只能到 T-5，往前留足余量
    archive_end = today - datetime.timedelta(days=6)
    frames = []

    # ① 历史段
    if archive_end > datetime.date.fromisoformat(WEATHER_START):
        daily = _open_meteo(
            "https://archive-api.open-meteo.com/v1/archive",
            lat, lon,
            {"start_date": WEATHER_START, "end_date": archive_end.isoformat()},
        )
        frames.append(pd.DataFrame({
            "date": daily["time"],
            "t_mean": daily.get("temperature_2m_mean"),
            "precip": daily.get("precipitation_sum"),
        }))

    # ② 近段（含未来 7 天预报，供实时预测使用）
    daily = _open_meteo(
        "https://api.open-meteo.com/v1/forecast",
        lat, lon,
        {"past_days": 92, "forecast_days": 16},
    )
    frames.append(pd.DataFrame({
        "date": daily["time"],
        "t_mean": daily.get("temperature_2m_mean"),
        "precip": daily.get("precipitation_sum"),
    }))

    df = pd.concat(frames, ignore_index=True)
    df = df.dropna(subset=["date"]).drop_duplicates(subset=["date"], keep="last")
    df["t_mean"] = pd.to_numeric(df["t_mean"], errors="coerce")
    df["precip"] = pd.to_numeric(df["precip"], errors="coerce")

    rows = []
    key = f"weather_{goods_id}"
    for _, r in df.iterrows():
        if pd.isna(r["t_mean"]):
            continue
        rows.append((
            "weather", key, goods_id, r["date"],
            round(float(r["t_mean"]), 4),
            None if pd.isna(r["precip"]) else round(float(r["precip"]), 4),
            region_name,
        ))
    return upsert_factors(rows, conn)


# ============================================================
# 二、库存采集（akshare 交易所仓单）
# ============================================================
def fetch_inventory_for_goods(goods_id, goods_name, conn=None):
    """
    采集某商品的交易所库存（仓单量）
    写入 factor_type='inventory'，factor_key=f'inv_{goods_id}'
    value1 = 库存量，value2 = 当日增减
    """
    symbol = INVENTORY_NAME_MAP.get(goods_name, goods_name)
    try:
        df = ak.futures_inventory_em(symbol=symbol)
    except Exception as e:
        print(f"    [库存跳过] {goods_name}({symbol}): {type(e).__name__}: {str(e)[:80]}")
        return 0
    if df is None or df.empty:
        return 0

    df = df.copy()
    df["日期"] = pd.to_datetime(df["日期"]).dt.date
    rows = []
    key = f"inv_{goods_id}"
    for _, r in df.iterrows():
        try:
            v1 = float(r["库存"])
        except (TypeError, ValueError):
            continue
        try:
            v2 = float(r["增减"]) if not pd.isna(r["增减"]) else None
        except (TypeError, ValueError):
            v2 = None
        rows.append(("inventory", key, goods_id, r["日期"], v1, v2, symbol))
    return upsert_factors(rows, conn)


# ============================================================
# 三、股指采集（新浪指数日线）
# ============================================================
INDEX_LIST = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
]


def fetch_index(conn=None):
    """
    采集大盘指数（全局因子，goods_id 为 NULL）
    factor_key = 'index_sh000001'
    value1 = 收盘价，value2 = 日涨跌幅%
    """
    total = 0
    for symbol, label in INDEX_LIST:
        try:
            df = ak.stock_zh_index_daily(symbol=symbol)
        except Exception as e:
            print(f"    [指数跳过] {label}: {type(e).__name__}: {str(e)[:80]}")
            continue
        if df is None or df.empty:
            continue

        df = df.copy()
        df["date"] = pd.to_datetime(df["date"]).dt.date
        df = df[df["date"] >= datetime.date.fromisoformat("2025-01-01")]
        df["chg"] = df["close"].astype(float).pct_change() * 100

        rows = []
        key = f"index_{symbol}"
        for _, r in df.iterrows():
            rows.append((
                "index", key, None, r["date"],
                round(float(r["close"]), 4),
                None if pd.isna(r["chg"]) else round(float(r["chg"]), 4),
                label,
            ))
        total += upsert_factors(rows, conn)
        print(f"    指数 {label}({symbol}): {len(rows)} 条")
    return total


# ============================================================
# 四、新闻采集（仅用于"市场情报"展示，不参与模型训练）
# ============================================================
def fetch_news(keyword, limit=10):
    """
    实时拉取某品种相关新闻，返回列表（不入库）
    新闻没有历史存档，无法作为训练特征，只适合作为 AI 分析的真实上下文。
    """
    try:
        df = ak.stock_news_em(symbol=keyword)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {str(e)[:100]}", "list": []}
    if df is None or df.empty:
        return {"list": []}

    items = []
    for _, r in df.head(limit).iterrows():
        items.append({
            "title": str(r.get("新闻标题", "")),
            "content": str(r.get("新闻内容", ""))[:300],
            "publishTime": str(r.get("发布时间", "")),
            "source": str(r.get("文章来源", "")),
            "url": str(r.get("新闻链接", "")),
        })
    return {"list": items}


# ============================================================
# 主流程
# ============================================================
def load_goods_list(conn=None):
    """读取期货农产品分类下的所有商品"""
    own = conn is None
    if own:
        conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT g.id, g.goods_name
                FROM goods g
                JOIN goods_category c ON c.id = g.category_id
                WHERE c.category_code = 'FUTURES'
                ORDER BY g.id
            """)
            return [(int(r[0]), r[1]) for r in cur.fetchall()]
    finally:
        if own:
            conn.close()


def main():
    parser = argparse.ArgumentParser(description="外部影响因子采集")
    parser.add_argument("--weather", action="store_true", help="只采天气")
    parser.add_argument("--inventory", action="store_true", help="只采库存")
    parser.add_argument("--index", action="store_true", help="只采指数")
    parser.add_argument("--goods", type=int, default=None, help="只采某个商品（天气+库存）")
    args = parser.parse_args()

    only_specific = args.weather or args.inventory or args.index
    do_weather = args.weather or not only_specific
    do_inventory = args.inventory or not only_specific
    do_index = args.index or not only_specific

    conn = get_conn()
    goods = load_goods_list(conn)
    if args.goods:
        goods = [g for g in goods if g[0] == args.goods]
    print(f"目标商品 {len(goods)} 个，开始采集外部因子...\n")

    t0 = time.time()
    n_weather = n_inv = 0

    if do_weather:
        print("[1/3] 采集主产区天气（Open-Meteo）...")
        for gid, name in goods:
            if gid not in REGION_MAP:
                print(f"  {name}({gid}) 无产区映射，跳过")
                continue
            try:
                n = fetch_weather_for_goods(gid, conn)
                n_weather += n
                print(f"  {name}({gid}) {REGION_MAP[gid][0]}: {n} 条")
            except Exception as e:
                print(f"  {name}({gid}) 天气失败: {type(e).__name__}: {str(e)[:100]}")
            time.sleep(0.4)   # 对免费 API 友好一点

    if do_inventory:
        print("\n[2/3] 采集交易所库存（东方财富仓单）...")
        for gid, name in goods:
            try:
                n = fetch_inventory_for_goods(gid, name, conn)
                n_inv += n
                if n:
                    print(f"  {name}({gid}): {n} 条")
            except Exception as e:
                print(f"  {name}({gid}) 库存失败: {type(e).__name__}: {str(e)[:100]}")
            time.sleep(0.3)

    n_idx = 0
    if do_index:
        print("\n[3/3] 采集大盘指数（新浪）...")
        n_idx = fetch_index(conn)

    conn.close()
    print(f"\n===== 采集完成，用时 {time.time() - t0:.1f}s =====")
    print(f"天气 {n_weather} 条 / 库存 {n_inv} 条 / 指数 {n_idx} 条")


if __name__ == "__main__":
    main()
