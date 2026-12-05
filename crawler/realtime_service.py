# -*- coding: utf-8 -*-
"""
第五周 · 实时预测服务（方案A：Python 常驻服务）
功能：
    用户对话触发"实时预测"时，Agent 调用本服务的 HTTP 接口，
    本服务实时训练并预测未来 N 天。

设计要点：
    1. **与离线口径一致**：先查 model_eval 表取该商品回测最优模型，
       再用 forecast_models 统一接口训练预测（不再写死 ARIMA）
    2. 置信区间：ARIMA 用解析区间，其他模型用回测残差 σ 近似（±1.96σ）
    3. 模型缓存：同一商品 + 同一预测天数，10 分钟内不重复训练
    4. 数据不足时返回友好提示，不抛异常

启动方式（在 crawler 目录、crawler 的 venv 里）：
    python realtime_service.py
默认端口 8001。

接口：
    GET /realtime/forecast?goods_id=4&days=7
    返回 JSON：
    {
        "code": 200,
        "goods_id": 4,
        "current_price": 9510.0,
        "current_date": "2026-11-05",
        "change_rate": 1.23,          // 月度变化率(%)，用于阈值判断
        "threshold": 10.0,            // 告警阈值快照
        "near_alert": false,          // 是否接近/超过阈值
        "predictions": [
            {"date": "2026-11-06", "price": 9500.0, "lower": 9400.0, "upper": 9600.0},
            ...
        ]
    }
"""
import os
import time
import datetime

os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import forecast_arima   # noqa: E402  复用价格序列读取与交易日推算
import forecast_models  # noqa: E402  多模型预测 + 置信区间
import monitor          # noqa: E402  复用阈值读取 + 月度变化率

try:
    from flask import Flask, request, jsonify  # noqa: E402
except ImportError:
    print("[错误] 缺少 flask，请先安装：pip install flask -i https://mirrors.aliyun.com/pypi/simple/")
    raise

app = Flask(__name__)


# 跨域支持：前端(5173)需要调用本服务(8001)
@app.after_request
def add_cors_headers(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "*"
    return resp


# 模型缓存：{goods_id: (时间戳, 结果dict)}
# 同一商品 10 分钟内不重复训练
_cache = {}
CACHE_TTL = 600  # 秒


def _get_monthly_change(goods_id):
    """读取某商品的月度变化率(%)，用于判断是否接近阈值"""
    try:
        ind = monitor.get_indicators(goods_id)
        if ind and not ind["monthly_chg"].empty:
            return float(ind["monthly_chg"].iloc[-1])
    except Exception:
        pass
    return 0.0


def _get_threshold(goods_id):
    """读取某商品的上涨阈值（用于判断是否接近告警）"""
    try:
        conn = monitor.get_conn()
        try:
            up_th, _ = monitor.get_thresholds(conn, goods_id)
            return up_th
        finally:
            conn.close()
    except Exception:
        pass
    return 10.0


def _get_best_model(goods_id):
    """
    从 model_eval 表读取该商品回测最优模型，保证与离线预测口径一致

    返回 (model_name, mape)
    - 无评估数据 / 模型不可用 -> 回退 ARIMA
    - 若库里记录的最优模型在当前环境不可用（例如 Prophet 依赖缺失），同样回退
    """
    row = None
    try:
        conn = monitor.get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT model_name, mape FROM model_eval "
                    "WHERE goods_id=%s AND is_best=1 LIMIT 1",
                    (goods_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
    except Exception:
        row = None

    if not row:
        return "ARIMA", None
    name = row[0]
    mape = float(row[1]) if row[1] is not None else None
    if name not in forecast_models.MODEL_REGISTRY:
        return "ARIMA", None
    return name, mape


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"code": 200, "status": "ok"})


@app.route("/realtime/forecast", methods=["GET"])
def realtime_forecast():
    """
    实时预测接口
    参数：goods_id(必填) days(可选，默认7)
    """
    goods_id = request.args.get("goods_id", type=int)
    days = request.args.get("days", default=7, type=int)

    # 参数校验
    if goods_id is None:
        return jsonify({"code": 400, "message": "缺少 goods_id 参数"}), 400
    if days <= 0:
        return jsonify({"code": 400, "message": "预测天数必须大于 0"}), 400

    # 查缓存（key 带上 days，避免不同预测天数互相覆盖）
    cache_key = (goods_id, days)
    now = time.time()
    cached = _cache.get(cache_key)
    if cached and (now - cached[0] < CACHE_TTL):
        result = dict(cached[1])
        result["cached"] = True
        return jsonify(result)

    # 读取价格序列 + 量仓外生特征
    try:
        series, exog = forecast_arima.load_price_series_with_exog(goods_id)
        if series is None or len(series) == 0:
            raise ValueError("该商品暂无价格数据")
        if len(series) < 30:
            raise ValueError(f"数据点不足（{len(series)} 条），至少需要 30 个交易日，建议延长采集周期")
    except ValueError as e:
        return jsonify({"code": 400, "goods_id": goods_id, "message": str(e)}), 400
    except Exception as e:
        return jsonify({"code": 500, "goods_id": goods_id, "message": f"数据读取失败: {e}"}), 500

    # 用「回测最优模型」预测，与离线预测保持同一口径
    model_name, model_mape = _get_best_model(goods_id)
    try:
        preds, lowers, uppers, meta = forecast_models.predict_with_interval(
            model_name, series, days, exog=exog
        )
    except Exception as e:
        # 最优模型预测失败时降级到 ARIMA，保证接口不整体失败
        try:
            model_name, model_mape = "ARIMA", None
            preds, lowers, uppers, meta = forecast_models.predict_with_interval(
                "ARIMA", series, days, exog=exog
            )
        except Exception as e2:
            return jsonify({
                "code": 500,
                "goods_id": goods_id,
                "message": f"预测失败: {e2}",
            }), 500

    # 预测日期：跳过周末（期货交易日）
    last_date = series.index[-1]
    dates = forecast_arima._next_trading_days(last_date, days)
    predictions = []
    for i in range(days):
        predictions.append({
            "date": dates[i].date().isoformat(),
            "price": round(float(preds[i]), 2),
            "lower": round(float(lowers[i]), 2),
            "upper": round(float(uppers[i]), 2),
        })

    # 月度变化率 + 阈值判断
    change_rate = _get_monthly_change(goods_id)
    threshold = _get_threshold(goods_id)
    near_alert = abs(change_rate) >= threshold * 0.8  # 接近 80% 阈值即提示关注

    result = {
        "code": 200,
        "goods_id": goods_id,
        "model": model_name,
        "model_mape": None if model_mape is None else round(model_mape, 4),
        "interval_type": meta.get("interval"),      # stat=解析区间，residual=残差估计
        "order": meta.get("order"),
        "aic": None if meta.get("aic") is None else round(meta["aic"], 2),
        "current_price": round(float(series.iloc[-1]), 2),
        "current_date": last_date.date().isoformat(),
        "change_rate": round(change_rate, 2),
        "threshold": threshold,
        "near_alert": near_alert,
        "predictions": predictions,
        "cached": False,
    }

    # 写入缓存
    _cache[cache_key] = (now, result)
    return jsonify(result)


@app.route("/model/importance", methods=["GET"])
def model_importance():
    """
    因子贡献度：训练一次全因子 XGBoost，返回各特征的重要性

    这是「外部因素到底有没有用」最直观的证据——前端用条形图展示
    模型在预测时更依赖价格自身历史，还是更依赖天气/量仓/大盘。
    """
    goods_id = request.args.get("goods_id", type=int)
    if not goods_id:
        return jsonify({"code": 400, "message": "缺少 goods_id"}), 400

    try:
        series, exog = forecast_arima.load_price_series_with_exog(goods_id)
        if series is None or len(series) < 40:
            return jsonify({"code": 400, "message": "数据不足，无法计算因子贡献度"}), 400

        # 触发一次全因子训练，forecast_models 会把重要性写进 _LAST_IMPORTANCE
        forecast_models.predict_xgboost(
            series, 7, exog, forecast_models.ALL_EXT_GROUPS, regularize=True
        )
        info = dict(forecast_models._LAST_IMPORTANCE)
    except Exception as e:
        return jsonify({"code": 500, "message": f"计算失败: {e}"}), 500

    features = info.get("features", {})
    # 中文可读名（前端直接展示）
    label_map = {
        "lag1": "前1日价格", "lag2": "前2日价格", "lag3": "前3日价格", "lag7": "前7日价格",
        "ma7": "7日均线", "ma14": "14日均线", "weekday": "星期", "month": "月份", "t": "时间趋势",
        "vol": "成交量", "vol_ma5": "5日均量", "vol_ratio": "量比",
        "oi": "持仓量", "oi_ma5": "5日均持仓", "oi_chg": "持仓变化率",
        "t_mean": "主产区均温", "precip_7d": "7日累计降水",
    }
    items = [
        {"feature": k, "label": label_map.get(k, k), "importance": round(float(v), 4)}
        for k, v in sorted(features.items(), key=lambda x: -x[1])
    ]
    # 按类别聚合，回答「整体上更依赖哪一类信息」
    def _group(k):
        if k in ("t_mean", "precip_7d"):
            return "weather"
        if k in ("vol", "vol_ma5", "vol_ratio", "oi", "oi_ma5", "oi_chg"):
            return "volume"
        if k in ("idx_chg_lag1", "idx_chg_ma5"):
            return "index"
        return "price"

    group_sum = {}
    for it in items:
        g = _group(it["feature"])
        group_sum[g] = round(group_sum.get(g, 0) + it["importance"], 4)

    return jsonify({
        "code": 200,
        "goods_id": goods_id,
        "groups": info.get("groups", []),
        "items": items,
        "groupSummary": group_sum,
    })


@app.route("/intel/news", methods=["GET"])
def intel_news():
    """
    实时新闻（市场情报页用）

    注意：新闻没有历史存档，因此不参与模型训练，只作为「解释价格波动」的真实依据。
    前端可把它展示在情报页，让用户看到近期影响该品种的具体事件。
    """
    goods_id = request.args.get("goods_id", type=int)
    keyword = request.args.get("keyword", type=str)
    if not keyword and goods_id:
        try:
            conn = forecast_arima.get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT goods_name FROM goods WHERE id = %s", (goods_id,))
                    row = cur.fetchone()
                    keyword = row[0] if row else None
            finally:
                conn.close()
        except Exception:
            keyword = None
    if not keyword:
        return jsonify({"code": 400, "message": "缺少 goods_id 或 keyword"}), 400

    # 品种名与新闻关键词对齐（如「鲜苹果」搜「苹果」更准）
    alias = {"猪肉": "生猪", "鲜苹果": "苹果", "淀粉": "玉米"}
    kw = alias.get(keyword, keyword)

    try:
        import external_factors
        data = external_factors.fetch_news(kw, limit=8)
    except Exception as e:
        return jsonify({"code": 500, "message": f"新闻获取失败: {e}", "list": []}), 500

    return jsonify({"code": 200, "keyword": kw, "count": len(data.get("list", [])), **data})


if __name__ == "__main__":
    # 容器内必须监听 0.0.0.0，否则其它容器/宿主机无法访问；
    # 本地开发仍可用 HOST=127.0.0.1 收紧。端口同样支持环境变量覆盖。
    host = os.environ.get("HOST", "127.0.0.1")   # 本地默认只监听回环；容器里由 HOST=0.0.0.0 覆盖
    port = int(os.environ.get("PORT", "8001"))
    print("=" * 50)
    print(f"实时预测服务启动，地址 {host}:{port}")
    print("接口: GET /realtime/forecast?goods_id=4&days=7")
    print("      GET /model/importance?goods_id=4      （因子贡献度）")
    print("      GET /intel/news?goods_id=4            （市场情报-新闻）")
    print("健康检查: GET /health")
    print("=" * 50)
    app.run(host=host, port=port, debug=False)
