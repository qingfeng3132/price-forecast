# -*- coding: utf-8 -*-
"""
多模型预测统一入口（替代单一 ARIMA 的预测步骤）

流程：
    1) 读取某商品的日价格序列
    2) 调 forecast_models.compare_and_forecast 做「多模型对比 + 回测 + 预测」
    3) 所有模型的未来 7 天预测写入 forecast 表（用 model_name 区分）
    4) 各模型的回测指标写入 model_eval 表（含是否最优标记）

运行：
    python forecast_multi.py            # 对全部期货农产品跑一遍
    python forecast_multi.py --goods 4  # 只跑某个商品（调试用）
"""
import sys

import numpy as np
import pandas as pd
import pymysql

import forecast_models
from forecast_arima import get_conn, load_price_series_with_exog, _next_trading_days

FORECAST_DAYS = 7
TEST_SIZE = 14  # 回测留出的测试集长度（约 3 周交易日）


def ensure_eval_table():
    """确保 model_eval 表存在（幂等，首次运行自动建表）"""
    ddl = """
        CREATE TABLE IF NOT EXISTS model_eval (
            id          BIGINT        NOT NULL AUTO_INCREMENT COMMENT '主键',
            goods_id    BIGINT        NOT NULL                COMMENT '关联goods.id',
            model_name  VARCHAR(50)   NOT NULL                COMMENT '模型名称',
            mae         DECIMAL(14,4) DEFAULT NULL            COMMENT '平均绝对误差',
            mape        DECIMAL(10,4) DEFAULT NULL            COMMENT '平均绝对百分比误差(%)',
            rmse        DECIMAL(14,4) DEFAULT NULL            COMMENT '均方根误差',
            is_best     TINYINT(1)    NOT NULL DEFAULT 0      COMMENT '是否最优模型(1是0否)',
            train_size  INT           DEFAULT NULL            COMMENT '训练样本数',
            test_size   INT           DEFAULT NULL            COMMENT '测试样本数',
            eval_time   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '评估时间',
            PRIMARY KEY(id),
            UNIQUE KEY uk_goods_model(goods_id, model_name)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='模型评估结果表'
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()


def save_results(goods_id, result, last_date):
    """
    写入预测结果与评估指标
    - forecast 表：删除该商品所有模型的旧预测后重新写入（避免残留）
    - model_eval 表：按 (goods_id, model_name) upsert
    """
    dates = _next_trading_days(last_date, FORECAST_DAYS)

    with get_conn() as conn:
        with conn.cursor() as cur:
            # 清掉该商品所有模型的旧预测（本次会全量重写）
            cur.execute("DELETE FROM forecast WHERE goods_id=%s", (goods_id,))

            for m in result["models"]:
                name = m["model_name"]
                # 置信度：用回测 MAPE 反推，比 AIC 直观（1 - MAPE/100，夹到 0~1）
                if m["mape"] is not None and not np.isnan(m["mape"]):
                    confidence = max(0.0, min(1.0, 1.0 - m["mape"] / 100.0))
                else:
                    confidence = None

                mape_valid = m["mape"] is not None and not np.isnan(m["mape"])
                basis = (
                    f"{name} 模型 {FORECAST_DAYS} 天预测，"
                    f"回测训练 {result['train_size']} 条 / 测试 {result['test_size']} 条"
                )
                if mape_valid:
                    basis += f"，MAPE={m['mape']:.2f}%"
                if m["is_best"]:
                    basis += "（本次对比最优模型）"

                for i, price in enumerate(m["predictions"]):
                    cur.execute(
                        "INSERT INTO forecast "
                        "(goods_id, forecast_date, forecast_price, model_name, confidence, basis_summary) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        (goods_id, dates[i].date(), float(price), name, confidence, basis),
                    )

                # 预测台账：只留「最优模型」和「朴素基线」两条线，
                # 供事后核算真实准确度（forecast 表每次会被清空，不能用来做历史统计）
                if name == result.get("best_model") or name == "Naive_last":
                    for i, price in enumerate(m["predictions"]):
                        cur.execute(
                            "INSERT INTO forecast_history "
                            "(goods_id, model_name, issue_date, target_date, horizon, forecast_price) "
                            "VALUES (%s, %s, %s, %s, %s, %s) "
                            "ON DUPLICATE KEY UPDATE forecast_price=VALUES(forecast_price)",
                            (goods_id, name, last_date, dates[i].date(), i + 1, float(price)),
                        )

                # 评估指标 upsert
                cur.execute(
                    "INSERT INTO model_eval "
                    "(goods_id, model_name, mae, mape, rmse, is_best, train_size, test_size) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "mae=VALUES(mae), mape=VALUES(mape), rmse=VALUES(rmse), "
                    "is_best=VALUES(is_best), train_size=VALUES(train_size), "
                    "test_size=VALUES(test_size), eval_time=CURRENT_TIMESTAMP",
                    (
                        goods_id,
                        name,
                        None if m["mae"] is None else round(m["mae"], 4),
                        None if m["mape"] is None or np.isnan(m["mape"]) else round(m["mape"], 4),
                        None if m["rmse"] is None else round(m["rmse"], 4),
                        m["is_best"],
                        result["train_size"],
                        result["test_size"],
                    ),
                )
        conn.commit()
    return len(result["models"]) * FORECAST_DAYS


def forecast_one(goods_id):
    """对单个商品做多模型对比 + 预测 + 入库"""
    series, exog = load_price_series_with_exog(goods_id)
    if series is None or len(series) == 0:
        raise ValueError("该商品无价格数据")
    if len(series) < 40:
        raise ValueError(f"数据点不足({len(series)}条)，至少需要 40 个点")

    result = forecast_models.compare_and_forecast(
        series, steps=FORECAST_DAYS, test_size=TEST_SIZE, exog=exog
    )
    n = save_results(goods_id, result, series.index[-1])
    return result, n


def main():
    ensure_eval_table()

    print(f"当前可用模型：{forecast_models.available_models()}")
    miss = forecast_models.unavailable_models()
    if miss:
        print(f"因依赖缺失未启用：{miss}")

    # 支持 --goods 单商品调试
    only_gid = None
    if "--goods" in sys.argv:
        idx = sys.argv.index("--goods")
        if idx + 1 < len(sys.argv):
            only_gid = int(sys.argv[idx + 1])

    if only_gid is not None:
        goods_list = pd.DataFrame([{"id": only_gid, "goods_name": f"goods_{only_gid}"}])
    else:
        sql = """
            SELECT id, goods_name FROM goods
            WHERE category_id = (SELECT id FROM goods_category WHERE category_code='FUTURES')
            ORDER BY id
        """
        with get_conn() as conn:
            goods_list = pd.read_sql(sql, conn)

    if goods_list.empty:
        print("无期货农产品品种，请先运行 init_catalog.py 初始化")
        return

    print(f"\n共 {len(goods_list)} 个品种需要多模型预测\n")
    for _, row in goods_list.iterrows():
        gid = int(row["id"])
        name = row["goods_name"]
        print(f"{'='*56}")
        print(f"=== {name}(goods_id={gid}) 多模型对比 ===")
        try:
            result, n = forecast_one(gid)
            print(f"  最优模型：{result['best_model']}")
            for m in result["models"]:
                mape = "N/A" if m["mape"] is None or np.isnan(m["mape"]) else f"{m['mape']:.2f}%"
                flag = " ★最优" if m["is_best"] else ""
                print(f"    {m['model_name']:<12} MAPE={mape:<8} 预测7天均价={np.mean(m['predictions']):.2f}{flag}")
            print(f"  已写入 forecast {n} 条")
        except Exception as e:
            print(f"  [失败] {type(e).__name__}: {e}")

    print("\n多模型预测全部完成！")


if __name__ == "__main__":
    main()
