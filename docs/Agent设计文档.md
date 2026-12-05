# Agent 设计文档

## 一、架构概览

Agent 是系统的"大脑"，负责理解用户自然语言，决定调用哪个后端工具，并组织回答。核心约束：**大模型只做意图识别、多轮追问、结果文本整理，禁止直接输出业务数据**，所有价格/预测/告警数据必须通过工具调用后端接口获取。

```
用户输入
   │
   ▼
┌──────────────────────────┐
│  Agent 服务（agent/，8002）│
│  ├─ intent.py   意图识别   │  规则优先 + DeepSeek 兜底
│  ├─ agent_state.py 状态机  │  IDLE→INTENT→EXECUTE→ASK→RESPOND
│  ├─ tools.py    工具封装   │  9 个工具，HTTP 调后端
│  └─ analyzer.py AI 分析    │  数据压缩 + LLM 生成分析
└──────────┬───────────────┘
           │ HTTP
   ┌───────┼──────────────┐
   ▼                       ▼
Java 后端(8080)         实时预测服务(8001)
   │                       │
   ▼                       ▼
      MySQL 数据库
```

## 二、意图识别（intent.py）

### 意图类型（6 类）

| 意图 | 说明 | 示例 |
|------|------|------|
| price_query | 查历史价格 | "查猪肉最近30天价格" |
| forecast | 价格预测 | "预测豆粕未来7天走势" |
| analysis | 价格分析（第5周） | "小麦为什么涨" |
| alert_query | 告警查询 | "看告警" |
| threshold | 阈值配置 | "设置阈值到15%" |
| chat | 闲聊 | "你好" |

### 分析意图二级维度

| analysis_type | 说明 | 关键词 |
|---------------|------|--------|
| trend | 趋势 | 走势/趋势/近期 |
| reason | 原因 | 为什么/原因 |
| compare | 对比 | 哪个/对比 |
| predict | 预测 | 未来/会涨 |

### 两段式策略

1. **规则优先**：关键词匹配（INTENT_KEYWORDS），命中直接返回，0 成本、毫秒级。
2. **DeepSeek 兜底**：规则未命中才调大模型，用 JSON 结构化输出。

### 商品映射动态化

商品名 → goods_id 映射在启动时从 `GET /api/goods` 动态加载（categoryId=5 的期货农产品），含别名表（小麦→玉米、蔬菜→鲜苹果、生猪→猪肉）。

## 三、状态机（agent_state.py）

五状态流转：

```
IDLE(待命) → INTENT(识别意图) → EXECUTE(调工具)
    ↑                               │
    │           参数不全 ↓          ▼
    └──── ASK(追问) ←───────── RESPOND(返回)
```

- **多轮指代消解**：上下文 `context` 保存上一轮商品名，省略商品时自动继承。
- **追问补齐**：需要商品的意图缺商品名时，进入 ASK 状态反问。
- **查询日志**：每次对话后写入 query_log 表。

## 四、工具封装（tools.py）

9 个工具，全部 HTTP 调用后端/实时预测服务：

| 工具 | 后端接口 | 功能 |
|------|---------|------|
| query_price | GET /api/price | 查历史价格 |
| query_forecast | GET /api/forecast | 查离线预测 |
| query_alerts | GET /api/alert | 查告警 |
| get_threshold | GET /api/alert/threshold | 查阈值 |
| set_threshold | POST /api/alert/threshold | 配阈值 |
| query_price_stats | GET /api/price/stats | 价格统计 |
| compare_goods | GET /api/price/compare | 多商品对比 |
| predict_price | GET 8001/realtime/forecast | 实时预测 |
| record_query_log | POST /api/query-log | 记查询日志 |

## 五、AI 分析（analyzer.py）

流程：取真实数据 → 压缩成紧凑文本 → 调 DeepSeek 生成分析。

**数据压缩**：价格列表超过 20 条时，只保留首 5 条 + 最高/最低 + 尾 5 条，避免 token 爆炸。

**硬约束**（system prompt）：
- 只能基于提供的数据分析，禁止编造数字
- 每个结论引用具体数字
- 数据不足时说明缺什么，不猜测
- 原因分析只做谨慎推断，不编造外部事件

## 六、实时预测（predict_price）

- 实时预测服务（8001）复用离线 ARIMA 训练逻辑，带 10 分钟模型缓存。
- 返回当前价、预测曲线、月度变化率、是否接近阈值。
- 降级：实时服务不可用时，自动降级返回离线预测结果。

## 七、多会话上下文隔离

Agent 服务（server.py）按 `session_id` 维护独立的状态机实例，不同会话上下文隔离，同一会话内保持多轮记忆。
