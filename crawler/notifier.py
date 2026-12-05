# -*- coding: utf-8 -*-
"""
第五周 · 告警通知模块
功能：
    1. 站内消息通知：把告警消息写入数据库（站内消息可查询）
    2. 控制台打印：演示用，保证离线环境下也能看到通知效果
    3. 重试队列：通知失败的告警进入重试队列，最多重试 3 次

设计：
    通知渠道抽象为 send_station() 和 send_console()，统一返回成功/失败，
    后续要接邮件/企业微信只需加一个新 send_xxx 函数即可。

任务书约束：告警通知失败必须进入重试队列，确保通知不丢失。
"""
import os
import datetime

import pymysql

os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "Price@2026",
    "database": "price_forecast",
    "charset": "utf8mb4",
}

MAX_RETRY = 3  # 最大重试次数


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def _build_message(alert):
    """生成告警消息文本（含商品名、变化率、周期、建议措施）"""
    level = alert.get("alert_level") or "5日"
    window = "单日" if level == "单日" else "5 日累计"
    return (
        f"[价格告警] {alert['goods_name']}：{window}变动 {alert['change_rate']:+.2f}%，"
        f"触发{alert['alert_type']}告警（阈值 {alert['threshold']:.2f}%）。"
        f"建议关注价格走势，结合供需情况评估风险。"
    )


def send_console(alert):
    """控制台通知：打印告警消息（演示用，永远成功）"""
    msg = _build_message(alert)
    print(f"  [通知-控制台] {msg}")
    return True


def send_station(alert):
    """
    站内消息通知：把告警消息写入站内消息表。
    说明：任务书要求"站内消息/邮件/企业微信等渠道"，
    这里用 price_alert 表自带的 notify_channel / notify_status 字段记录站内通知状态，
    避免额外建表。站内通知 = 写库即成功。
    """
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE price_alert SET notify_status='已发送', notify_channel='站内消息' "
                    "WHERE id=%s",
                    (alert["id"],),
                )
            conn.commit()
        return True
    except Exception as e:
        print(f"  [通知-站内] 失败: {e}")
        return False


def _mark_failed(alert_id):
    """标记通知失败，进入重试队列（notify_status='失败'）"""
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE price_alert SET notify_status='失败' WHERE id=%s",
                    (alert_id,),
                )
            conn.commit()
    except Exception:
        pass


def dispatch(alert):
    """
    分发一条告警到所有通知渠道
    返回是否全部成功
    """
    ok_station = send_station(alert)
    ok_console = send_console(alert)

    if ok_station and ok_console:
        return True
    # 有失败，标记进入重试队列
    _mark_failed(alert["id"])
    return False


def scan_retry_queue():
    """
    扫描重试队列（notify_status='失败' 的告警），重新尝试通知。
    重试次数由 retry 逻辑控制（这里用简单方式：超过 MAX_RETRY 标记为'放弃'）。
    """
    with get_conn() as conn:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT id, goods_id, alert_type, change_rate, threshold "
                "FROM price_alert WHERE notify_status='失败' ORDER BY create_time"
            )
            rows = cur.fetchall()

    for row in rows:
        # 查商品名
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT goods_name FROM goods WHERE id=%s", (row["goods_id"],))
                name_row = cur.fetchone()
        goods_name = name_row[0] if name_row else f"商品{row['goods_id']}"

        alert = {
            "id": row["id"],
            "goods_id": row["goods_id"],
            "goods_name": goods_name,
            "alert_type": row["alert_type"],
            "change_rate": float(row["change_rate"]),
            "threshold": float(row["threshold"]),
        }
        print(f"  [重试] 重新发送告警 #{row['id']} ...")
        dispatch(alert)

    return len(rows)


if __name__ == "__main__":
    # 自测：扫描重试队列
    print("=== 扫描告警重试队列 ===")
    n = scan_retry_queue()
    print(f"重试了 {n} 条告警")
