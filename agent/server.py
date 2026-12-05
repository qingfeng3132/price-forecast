# -*- coding: utf-8 -*-
"""
第五周 · Agent 对外 HTTP 服务
功能：
    把 Agent 状态机包装成 HTTP 接口，供前端对话界面调用。
    前端 POST 用户消息 -> 返回 Agent 回复。

启动方式（在 agent 目录、agent 的 venv 里）：
    python server.py
默认端口 8002。

接口：
    POST /chat          {"message": "查猪肉最近30天价格", "session_id": "xxx"}
    返回 {"reply": "...", "intent": "...", "state": "..."}
    GET  /health        健康检查
"""
import json
import os
import time
import uuid

from flask import Flask, request, jsonify, Response, stream_with_context

from agent_state import PriceAgentStateMachine
import intent as intent_module

app = Flask(__name__)


# 跨域支持：前端(5173)需要调用本服务(8002)
@app.after_request
def add_cors_headers(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "*"
    return resp


# 全局状态机实例（单例，多轮对话依赖它保存上下文）
_agent = PriceAgentStateMachine()

# 可选：按 session_id 维护多会话上下文
# 简单起见这里用单例，如需多会话隔离可扩展为 dict[session_id] -> PriceAgentStateMachine
_sessions = {}


def get_session(session_id):
    """获取或创建会话对应的状态机（多会话上下文隔离）"""
    if session_id and session_id in _sessions:
        return _sessions[session_id]
    sm = PriceAgentStateMachine()
    sm.session_id = session_id or "default"
    if session_id:
        _sessions[session_id] = sm
    return sm


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"code": 200, "status": "ok"})


@app.route("/chat", methods=["POST"])
def chat():
    """
    对话接口
    请求体：{"message": "用户输入", "session_id": "可选会话ID"}
    返回：{"reply": "回复文本", "intent": "意图", "state": "状态"}
    """
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    session_id = data.get("session_id") or str(uuid.uuid4())

    if not message:
        return jsonify({"code": 400, "reply": "消息不能为空"}), 400

    sm = get_session(session_id)

    start = time.time()
    try:
        reply, state = sm.handle(message)
        # 识别意图（用于前端展示）
        intent = sm.context.get("last_intent", "chat")
    except Exception as e:
        reply = f"[系统异常] {e}"
        state = "ERROR"
        intent = "error"

    elapsed_ms = int((time.time() - start) * 1000)

    # 记录响应耗时（更新最近一条日志的 response_time）
    try:
        import tools
        tools.record_query_log(
            user_id="demo-user",
            session_id=session_id,
            query_content=message,
            intent_type=intent,
            response_time_ms=elapsed_ms,
        )
    except Exception:
        pass

    return jsonify({
        "code": 200,
        "reply": reply,
        "intent": intent,
        "state": state,
        "responseTimeMs": elapsed_ms,
        "session_id": session_id,
    })


def _sse(event, payload):
    """构造一条 SSE 事件（data 必须是单行 JSON）"""
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.route("/chat/stream", methods=["POST"])
def chat_stream():
    """
    流式对话（SSE）

    事件序列：
      event: thinking  —— 已连接，正在分析（前端显示"思考中"）
      event: meta      —— 意图与状态识别完成
      event: chunk     —— 正文片段（前端逐段追加，形成打字机效果）
      event: done      —— 结束，附带耗时与 session_id

    说明：这里的「流式」是「结果分块推送」，不是模型 token 级流式。
    因为本项目多数回答由工具结果模板拼接而成（不是大模型逐字生成），
    分块推送即可获得接近的阅读体验，且实现稳定可靠。
    """
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    session_id = data.get("session_id") or str(uuid.uuid4())
    if not message:
        return jsonify({"code": 400, "reply": "消息不能为空"}), 400

    def generate():
        # 先吐一条，让浏览器立刻建立连接、前端可以马上显示"正在分析"
        yield _sse("thinking", {"session_id": session_id})

        start = time.time()
        sm = get_session(session_id)
        try:
            reply, state = sm.handle(message)
            intent = sm.context.get("last_intent", "chat")
        except Exception as e:
            reply, state, intent = f"[系统异常] {e}", "ERROR", "error"

        elapsed_ms = int((time.time() - start) * 1000)
        yield _sse("meta", {"intent": intent, "state": state})

        # 分块推送正文：每块 6 字、间隔 20ms，
        # 短回答约半秒、长回答约两秒，接近「逐字生成」的阅读节奏
        text = reply or ""
        step = 6
        for i in range(0, len(text), step):
            yield _sse("chunk", {"text": text[i:i + step]})
            time.sleep(0.02)
        if not text:
            yield _sse("chunk", {"text": ""})

        # 记录查询日志
        try:
            import tools
            tools.record_query_log(
                user_id="demo-user",
                session_id=session_id,
                query_content=message,
                intent_type=intent,
                response_time_ms=elapsed_ms,
            )
        except Exception:
            pass

        yield _sse("done", {
            "intent": intent,
            "state": state,
            "responseTimeMs": elapsed_ms,
            "session_id": session_id,
        })

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.route("/goods", methods=["GET"])
def goods_list():
    """返回可查询的商品列表（供前端下拉选择）"""
    try:
        names = intent_module.list_goods_names()
        return jsonify({"code": 200, "goods": names})
    except Exception as e:
        return jsonify({"code": 500, "message": str(e)}), 500


if __name__ == "__main__":
    # 容器内必须监听 0.0.0.0，否则 Nginx / 宿主机无法访问
    host = os.environ.get("HOST", "127.0.0.1")   # 本地默认只监听回环；容器里由 HOST=0.0.0.0 覆盖
    port = int(os.environ.get("PORT", "8002"))
    print("=" * 50)
    print(f"Agent 对话服务启动，地址 {host}:{port}")
    print("接口: POST /chat  {\"message\": \"...\"}")
    print("健康检查: GET /health")
    print("=" * 50)
    app.run(host=host, port=port, debug=False)
