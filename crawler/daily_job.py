# -*- coding: utf-8 -*-
"""
第四周 · 统一离线预测定时任务（每日批处理）
功能：把各环节串成一条完整流水线，每天定时自动执行
    ① 拉取最新价格数据（fetch_history：akshare 拉期货日K入库）
    ② 采集外部影响因子（external_factors：主产区天气 / 交易所库存 / 大盘指数）
    ③ 多模型训练预测（forecast_multi：ARIMA/XGBoost/HoltWinters/基线 对比后选最优写库）
    ④ 监控告警（monitor：5日趋势 + 单日异动，阈值按品种自适应）
    ⑤ 告警通知重试（notifier：扫描通知失败队列并重发）

运行方式：
    python daily_job.py            # 立即跑一次，然后每天 18:00 自动跑
    python daily_job.py --once     # 只跑一次，不进入定时循环
"""
import os
import sys
import time
import datetime

# ① 禁用系统代理（爬虫需要）
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

import schedule  # noqa: E402

# ② 复用各模块（import 时不会触发它们的 main，因为有 __main__ 保护）
import fetch_history     # noqa: E402
import external_factors  # noqa: E402  外部影响因子采集（天气/库存/指数）
import forecast_multi    # noqa: E402  多模型对比预测（替代单一 ARIMA）
import monitor           # noqa: E402
import notifier          # noqa: E402  告警通知重试队列


def run_pipeline():
    """
    完整流水线：拉数据 -> 训练预测 -> 监控告警
    每步独立 try，单步失败不影响后续步骤
    """
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{'='*60}")
    print(f"[{now}] ===== 开始每日离线预测流水线 =====")

    # 步骤①：拉最新数据
    print(f"\n[步骤1/6] 拉取最新期货数据...")
    try:
        fetch_history.main()
        print("[步骤1/6] ✅ 数据拉取完成")
    except Exception as e:
        print(f"[步骤1/6] ❌ 数据拉取失败: {e}")

    # 步骤②：采集外部影响因子（天气 / 库存 / 大盘指数）
    # 必须在预测之前：模型训练要用到这些外生特征
    print(f"\n[步骤2/6] 采集外部影响因子（主产区天气/交易所库存/大盘指数）...")
    try:
        external_factors.main()
        print("[步骤2/6] ✅ 外部因子采集完成")
    except Exception as e:
        print(f"[步骤2/6] ❌ 外部因子采集失败: {e}")

    # 步骤③：多模型训练 + 对比选优 + 预测
    print(f"\n[步骤3/6] 多模型训练预测（ARIMA/XGBoost/HoltWinters/基线，含量仓·天气·大盘因子）...")
    try:
        forecast_multi.main()
        print("[步骤3/6] ✅ 预测完成")
    except Exception as e:
        print(f"[步骤3/6] ❌ 预测失败: {e}")

    # 步骤④：监控告警（5 日趋势 + 单日异动，阈值按品种自适应）
    print(f"\n[步骤4/6] 检查价格异动并触发告警...")
    try:
        monitor.main()
        print("[步骤4/6] ✅ 监控完成")
    except Exception as e:
        print(f"[步骤4/6] ❌ 监控失败: {e}")

    # 步骤⑤：扫描告警通知重试队列（通知失败的重试）
    print(f"\n[步骤5/6] 扫描告警通知重试队列...")
    try:
        n = notifier.scan_retry_queue()
        print(f"[步骤5/6] ✅ 重试队列处理完成（重试 {n} 条）")
    except Exception as e:
        print(f"[步骤5/6] ❌ 重试队列处理失败: {e}")

    # 步骤⑥：回填预测台账的真实值（把今天到期的预测和真实行情对上）
    print(f"\n[步骤6/6] 回填预测台账真实值...")
    try:
        from update_actuals import get_conn as _acc_conn, refresh_actuals
        _c = _acc_conn()
        try:
            n_base, n_actual = refresh_actuals(_c)
        finally:
            _c.close()
        print(f"[步骤6/6] ✅ 台账回填完成（基准价 {n_base} 条，真实值 {n_actual} 条）")
    except Exception as e:
        print(f"[步骤6/6] ❌ 台账回填失败: {e}")

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n[{now}] ===== 流水线执行完毕 =====")


def main():
    """入口：先跑一次，然后每天定时跑"""
    # 立即先跑一次
    run_pipeline()

    # 如果是 --once 参数，跑完就退出（用于手动触发/测试）
    if "--once" in sys.argv:
        print("\n（--once 模式，执行一次后退出）")
        return

    # 每天 18:00 自动跑（期货收盘后，数据已更新）
    schedule.every().day.at("18:00").do(run_pipeline)
    print("\n定时任务已启动：每天 18:00 自动执行离线预测流水线")
    print("按 Ctrl+C 停止")

    # 常驻循环
    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    main()
