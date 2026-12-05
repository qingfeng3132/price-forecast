# -*- coding: utf-8 -*-
"""
第四周 · Agent 工具封装模块
把价格查询、预测、告警查询、阈值配置封装成独立工具函数，
每个工具通过 HTTP 调用 Java 后端接口获取真实数据。

任务书约束：所有数据库读写必须封装为独立工具，Agent 按需调用，
禁止 LLM 直接输出业务数据。
"""
import datetime

import requests

import config


def _get(url, params=None):
    """GET 请求后端，返回 JSON"""
    resp = requests.get(config.BACKEND_BASE + url, params=params, timeout=15)
    resp.raise_for_status()
    return resp.json()


def _post(url, json_data):
    """POST 请求后端，返回 JSON"""
    resp = requests.post(config.BACKEND_BASE + url, json=json_data, timeout=15)
    resp.raise_for_status()
    return resp.json()


# ===== 工具 1：价格查询 =====
def query_price(goods_id, days=30):
    """
    查询某商品最近 N 天的价格
    返回结构化的价格列表（日期 + 价格 + 涨跌幅）
    """
    end = datetime.date.today()
    start = end - datetime.timedelta(days=days)
    data = _get("/api/price", params={
        "goodsId": goods_id,
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
    })
    return data


# ===== 工具 2：价格预测 =====
def query_forecast(goods_id):
    """
    查询某商品的未来 7 天预测（ARIMA 模型）
    返回预测列表（预测日期 + 预测价格 + 置信度等）
    """
    return _get("/api/forecast", params={"goodsId": goods_id})


# ===== 工具 3：告警查询 =====
def query_alerts(goods_id=None):
    """
    查询告警记录，goods_id 为 None 时查全部
    """
    params = {}
    if goods_id is not None:
        params["goodsId"] = goods_id
    return _get("/api/alert", params=params)


# ===== 工具 4：阈值查询 =====
def get_threshold(goods_id=None):
    """
    查询阈值配置，goods_id 为 None 时查全部
    """
    params = {}
    if goods_id is not None:
        params["goodsId"] = goods_id
    return _get("/api/alert/threshold", params=params)


# ===== 工具 5：阈值配置 =====
def set_threshold(goods_id, up_threshold, down_threshold):
    """
    设置某商品的上涨/下跌预警阈值
    """
    return _post("/api/alert/threshold", {
        "goodsId": goods_id,
        "upThreshold": up_threshold,
        "downThreshold": down_threshold,
    })


# ===== 工具 6：价格统计（第五周新增）=====
def query_price_stats(goods_id, days=30):
    """
    查询某商品最近 N 天的统计信息（均价/最高/最低/波动幅度）
    """
    return _get("/api/price/stats", params={"goodsId": goods_id, "days": days})


# ===== 工具 7：多商品对比（第五周新增）=====
def compare_goods(goods_ids, days=30):
    """
    对比多个商品最近 N 天的价格走势
    goods_ids 形如 "1,2,3"（逗号分隔的商品 ID）
    """
    return _get("/api/price/compare", params={"goodsIds": goods_ids, "days": days})


# ===== 工具 8：实时预测（第五周新增，predict_price）=====
def predict_price(goods_id, days=7):
    """
    实时预测某商品未来 N 天价格（调用实时预测服务，实时训练 ARIMA）
    返回当前价、预测曲线、变化率、是否接近告警阈值
    """
    try:
        resp = requests.get(
            config.REALTIME_BASE + "/realtime/forecast",
            params={"goods_id": goods_id, "days": days},
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException:
        # 实时预测服务不可用，降级返回离线预测结果
        fallback = query_forecast(goods_id)
        return {"code": 200, "goods_id": goods_id, "fallback": True,
                "message": "实时预测服务不可用，已返回离线预测结果", "offline": fallback}


# ===== 工具 9：记录查询日志（第五周新增）=====
def record_query_log(user_id, session_id, query_content, intent_type, response_time_ms):
    """
    记录一条用户查询日志（写入 query_log 表）
    """
    return _post("/api/query-log", {
        "userId": user_id,
        "sessionId": session_id,
        "queryContent": query_content,
        "intentType": intent_type,
        "responseTimeMs": response_time_ms,
    })


# ===== 工具 10：外部影响因子情报（天气 / 库存 / 大盘）=====
def query_intel(goods_id):
    """
    查询某商品的市场情报摘要：主产区天气、交易所库存、大盘情绪
    返回各因子的最新值与近期趋势小结
    """
    return _get("/api/factor/intel", params={"goodsId": goods_id})


# ===== 工具 11：近期相关新闻（供「解释价格波动」使用）=====
def query_news(goods_id, limit=4):
    """
    查询某商品近期相关新闻（调用实时服务，实时抓取）
    新闻没有历史存档，因此只作为「解释当前波动」的真实依据，不参与模型训练。
    """
    try:
        resp = requests.get(
            config.REALTIME_BASE + "/intel/news",
            params={"goods_id": goods_id},
            timeout=25,
        )
        resp.raise_for_status()
        data = resp.json()
        items = data.get("list") or []
        return {"code": 200, "list": items[:limit]}
    except requests.RequestException:
        return {"code": 500, "list": [], "message": "新闻服务不可用"}


# 工具注册表：供 Agent 状态机调用
TOOLS = {
    "query_price": query_price,
    "query_forecast": query_forecast,
    "query_alerts": query_alerts,
    "get_threshold": get_threshold,
    "set_threshold": set_threshold,
    "query_price_stats": query_price_stats,
    "compare_goods": compare_goods,
    "predict_price": predict_price,
    "record_query_log": record_query_log,
    "query_intel": query_intel,
    "query_news": query_news,
}


if __name__ == "__main__":
    # 自测：查猪肉最近30天价格
    print("=== 查猪肉最近30天价格 ===")
    prices = query_price(4, days=30)
    print(f"返回 {len(prices)} 条")
    if prices:
        print("最近3条：")
        for p in prices[-3:]:
            print(f"  {p.get('priceDate')}  价格={p.get('price')}  涨跌={p.get('changeRate')}")

    print("\n=== 查猪肉预测 ===")
    forecast = query_forecast(4)
    print(f"返回 {len(forecast)} 条预测")
    if forecast:
        for f in forecast[:3]:
            print(f"  {f.get('forecastDate')}  预测={f.get('forecastPrice')}")

    print("\n=== 查告警 ===")
    alerts = query_alerts()
    print(f"返回 {len(alerts)} 条告警")
