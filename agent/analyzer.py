# -*- coding: utf-8 -*-
"""
第五周 · AI 价格分析模块
功能：
    把工具查到的真实数据压缩成紧凑文本，连同用户问题一起交给 DeepSeek，
    让大模型生成"有数据支撑"的自然语言分析。

任务书硬约束：
    LLM 不能直接编造价格数据，所有分析必须基于数据库中的真实数据。
    因此本模块的做法是：先把真实数据作为上下文喂给 LLM，要求 LLM 只引用给定数据。

分析维度（analysis_type）：
    trend    趋势：描述价格近期走势
    reason   原因：分析价格涨跌的可能原因（基于数据变化，谨慎归因）
    compare  对比：对比多个商品的波动/价格
    predict  预测：基于趋势给出预判（参考预测数据）
"""
import json

from openai import OpenAI

import config


def _get_client():
    return OpenAI(
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL,
    )


# 分析用的 system prompt
ANALYSIS_PROMPT = """你是商品价格预测系统的数据分析助手。

【重要约束】
1. 你只能基于下面提供的【真实数据】进行分析，禁止编造任何数据中不存在的价格数字。
2. 每个结论都要引用数据中的具体数字作为支撑。
3. 数据不足以回答时，直接说明"缺少什么数据"，不要凭空猜测。
4. 回答要通俗易懂，用中文，分点或分段，控制在 300 字以内。
5. 涉及"原因"分析时：可以引用【外部影响因素】（天气/库存/大盘）与【近期相关新闻标题】中的真实信息，
   但**不能编造**数据中没有的事件、政策或数字。若这些信息不足以解释涨跌，要如实说明"从现有数据看无法确定具体原因"。

请根据数据回答问题。
"""


def _compress_price_list(data, max_points=20):
    """把价格列表压缩成紧凑文本（只保留首、尾、最高、最低等关键点，避免 token 爆炸）"""
    if not data:
        return "（无数据）"
    if len(data) <= max_points:
        lines = [f"{p.get('priceDate')} {p.get('price')}{p.get('priceUnit', '')}" for p in data]
        return "\n".join(lines)

    # 数据太多，抽样：首 5 条 + 最高/最低 + 尾 5 条
    head = data[:5]
    tail = data[-5:]
    max_p = max(data, key=lambda p: float(p.get('price', 0) or 0))
    min_p = min(data, key=lambda p: float(p.get('price', 0) or 0))
    lines = [f"{p.get('priceDate')} {p.get('price')}" for p in head]
    lines.append(f"... 最高 {max_p.get('priceDate')} {max_p.get('price')}；最低 {min_p.get('priceDate')} {min_p.get('price')} ...")
    lines += [f"{p.get('priceDate')} {p.get('price')}" for p in tail]
    return "\n".join(lines)


def analyze(analysis_type, question, data_context):
    """
    调用 DeepSeek 生成分析回答
    参数：
        analysis_type: trend/reason/compare/predict
        question: 用户原始问题
        data_context: 字符串形式的数据上下文（已压缩）
    返回：分析文本
    """
    client = _get_client()

    user_content = (
        f"【分析维度】{analysis_type}\n"
        f"【用户问题】{question}\n\n"
        f"【真实数据】\n{data_context}\n\n"
        f"请基于以上数据进行分析回答。"
    )

    resp = client.chat.completions.create(
        model=config.DEEPSEEK_MODEL,
        messages=[
            {"role": "system", "content": ANALYSIS_PROMPT},
            {"role": "user", "content": user_content},
        ],
        temperature=0.3,  # 分析可稍灵活，但别太发散
    )
    return resp.choices[0].message.content.strip()


def build_data_context(analysis_type, goods_id, days, goods_name=None, extra=None):
    """
    根据分析维度，调用工具取数并构建数据上下文文本。
    返回 (data_context 字符串, 结构化数据 dict 供前端展示)
    """
    import tools

    ctx_parts = []
    structured = {}

    if analysis_type == "compare":
        # 对比：需要多个商品，这里由调用方传入 extra(goods_ids)
        if extra and extra.get("goods_ids"):
            data = tools.compare_goods(extra["goods_ids"], days)
            structured["compare"] = data
            for item in data:
                ctx_parts.append(f"【{item.get('goodsName')}】")
                prices = item.get("list", [])
                ctx_parts.append(_compress_price_list(prices, max_points=10))
                if prices:
                    first = float(prices[0].get("price", 0) or 0)
                    last = float(prices[-1].get("price", 0) or 0)
                    chg = (last - first) / first * 100 if first else 0
                    ctx_parts.append(f"（区间涨跌 {chg:.2f}%）")
        else:
            ctx_parts.append("（缺少对比商品）")

    elif analysis_type == "predict":
        # 预测：优先实时预测，降级离线预测
        try:
            pred = tools.predict_price(goods_id, days=7)
            structured["predict"] = pred
            if pred.get("code") == 200 and pred.get("predictions"):
                ctx_parts.append(f"【{goods_name or '该商品'}】当前价 {pred.get('current_price')}")
                ctx_parts.append(f"月度变化率 {pred.get('change_rate')}%，告警阈值 {pred.get('threshold')}%")
                pred_lines = [f"  {p.get('date')} 预测 {p.get('price')}" for p in pred["predictions"]]
                ctx_parts.append("未来预测：\n" + "\n".join(pred_lines))
            else:
                ctx_parts.append(pred.get("message", "预测失败"))
        except Exception as e:
            ctx_parts.append(f"（预测失败：{e}）")

    else:
        # trend / reason：查历史价格 + 统计
        stats = tools.query_price_stats(goods_id, days)
        prices = tools.query_price(goods_id, days)
        structured["stats"] = stats
        structured["prices"] = prices

        ctx_parts.append(f"【{goods_name or '该商品'}】最近 {days} 天价格统计：")
        if stats.get("code") == 200 and stats.get("count", 0) > 0:
            ctx_parts.append(
                f"  均价 {stats.get('avgPrice')}，最高 {stats.get('maxPrice')}，"
                f"最低 {stats.get('minPrice')}，波动幅度 {stats.get('rangePercent')}%"
            )
        ctx_parts.append("价格走势：")
        ctx_parts.append(_compress_price_list(prices))

        # ===== 外部影响因素：让分析有「价格之外」的依据 =====
        # 这一块是本项目区别于「只看价格曲线」的关键：
        # 天气、库存、大盘都来自真实数据源，可以引用，但不能编造。
        try:
            intel = tools.query_intel(goods_id)
            structured["intel"] = intel
            ext_lines = []
            w = intel.get("weather") or {}
            inv = intel.get("inventory") or {}
            idx = intel.get("index") or {}
            if w.get("available"):
                ext_lines.append(f"  主产区天气（{w.get('region')}）：{w.get('summary')}")
            if inv.get("available"):
                ext_lines.append(f"  交易所库存：{inv.get('summary')}")
            if idx.get("available"):
                ext_lines.append(f"  大盘情绪：{idx.get('summary')}")
            if ext_lines:
                ctx_parts.append("")
                ctx_parts.append("【外部影响因素】")
                ctx_parts.extend(ext_lines)
        except Exception:
            pass

        # ===== 近期新闻：仅在「原因」分析时提供，作为真实事件依据 =====
        if analysis_type == "reason":
            try:
                news = tools.query_news(goods_id, limit=4)
                items = news.get("list") or []
                if items:
                    structured["news"] = items
                    ctx_parts.append("")
                    ctx_parts.append("【近期相关新闻标题】")
                    for n in items:
                        ctx_parts.append(
                            f"  · {str(n.get('publishTime', ''))[:10]} {n.get('title', '')}"
                        )
            except Exception:
                pass

    return "\n".join(ctx_parts), structured


if __name__ == "__main__":
    # 自测：分析猪肉趋势
    ctx, structured = build_data_context("trend", 4, 30, goods_name="猪肉")
    print("=== 数据上下文 ===")
    print(ctx)
    print("\n=== AI 分析 ===")
    result = analyze("trend", "猪肉最近30天价格走势如何", ctx)
    print(result)
