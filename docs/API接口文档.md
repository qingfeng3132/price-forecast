# API 接口文档

后端基础地址：`http://localhost:8080`

所有接口返回 JSON。时间格式 `yyyy-MM-dd`。

## 一、商品相关

### 1. 查询商品列表
`GET /api/goods`
返回所有商品（含 categoryId 字段）。

### 2. 查询单个商品
`GET /api/goods/{id}`

## 二、价格数据

### 3. 查询历史价格
`GET /api/price?goodsId=4&startDate=2026-10-01&endDate=2026-11-01`
返回价格列表（日期、价格、单位、涨跌幅）。

### 4. 批量导入价格
`POST /api/price/import`
请求体：
```json
[{"goodsId":4,"price":16.06,"priceUnit":"元/吨","region":"全国","priceDate":"2026-11-01"}]
```

### 5. 价格统计
`GET /api/price/stats?goodsId=4&days=30`
返回：
```json
{"code":200,"goodsId":4,"count":30,"avgPrice":9500.0,"maxPrice":9800.0,"minPrice":9200.0,"rangePercent":6.52,"startDate":"...","endDate":"..."}
```
边界：`days<=0` 返回 `{"code":400,"message":"天数必须大于 0"}`。

### 6. 多商品价格对比
`GET /api/price/compare?goodsIds=1,2,3&days=30`
返回：
```json
[{"goodsId":1,"goodsName":"猪肉","list":[{"date":"...","price":9500.0}]}]
```

## 三、价格预测

### 7. 离线预测查询
`GET /api/forecast?goodsId=4`
返回某商品**回测最优模型**的未来 7 天预测（无评估数据时回退 ARIMA）。

### 8. 实时预测（实时训练）
`GET http://localhost:8001/realtime/forecast?goods_id=4&days=7`

口径与离线预测一致：先查 `model_eval` 取该商品回测最优模型，再实时训练预测。
返回：
```json
{
  "code": 200,
  "goods_id": 4,
  "model": "ARIMA",
  "model_mape": 1.5071,
  "interval_type": "stat",
  "order": [0, 1, 1],
  "aic": 6158.06,
  "current_price": 9465.0,
  "current_date": "2026-12-02",
  "change_rate": 0.55,
  "threshold": 10.0,
  "near_alert": false,
  "predictions": [
    {"date": "2026-12-03", "price": 9465.92, "lower": 9100.51, "upper": 9831.34}
  ]
}
```

字段说明：
- `model`：本品种回测最优模型（ARIMA / HoltWinters / XGBoost / Naive_*）
- `model_mape`：该模型的回测 MAPE（%），可用于衡量可信度
- `interval_type`：`stat` = ARIMA 解析置信区间；`residual` = 用回测残差 σ 估计的 ±1.96σ 区间
- `order` / `aic`：仅 ARIMA 模型返回

边界：数据不足 30 条返回 `{"code":400,"message":"数据点不足..."}`；最优模型预测异常时自动降级为 ARIMA。

## 四、告警管理

### 9. 查询告警记录
`GET /api/alert`（全部，返回 List）
`GET /api/alert?page=1&pageSize=10`（分页，返回 `{total, page, pageSize, list}`）
筛选参数：`goodsId`、`alertType`(上涨/下跌)、`status`(未处理/已处理/已忽略)、`startDate`、`endDate`。

### 10. 告警统计
`GET /api/alert/stats`
返回：
```json
{"byStatus":[{"status":"未处理","cnt":2}],"byType":[{"type":"上涨","cnt":1}]}
```

### 11. 更新告警状态
`PUT /api/alert/{id}/status`
请求体：`{"status":"已处理"}`（只能是 未处理/已处理/已忽略）。

### 12. 查询阈值配置
`GET /api/alert/threshold?goodsId=4`

### 13. 保存阈值配置
`POST /api/alert/threshold`
请求体：`{"goodsId":4,"upThreshold":15,"downThreshold":10}`

## 五、查询日志

### 14. 记录查询日志
`POST /api/query-log`
请求体：`{"userId":"u1","sessionId":"s1","queryContent":"查猪肉价格","intentType":"price_query","responseTimeMs":120}`

### 15. 查询最近日志
`GET /api/query-log?limit=50`

## 六、Agent 对话服务

`POST http://localhost:8002/chat`
请求体：`{"message":"查猪肉最近30天价格","session_id":"xxx"}`
返回：`{"code":200,"reply":"...","intent":"price_query","state":"RESPOND","responseTimeMs":1234,"session_id":"xxx"}`

`GET http://localhost:8002/goods` 返回可查询商品名列表。

## 七、多模型预测对比（优化项）

### 16. 单商品最优模型预测
`GET /api/forecast?goodsId=4`
返回该商品**回测最优模型**的未来 7 天预测（无评估数据时回退 ARIMA）。

### 17. 多模型对比
`GET /api/forecast/compare?goodsId=4`

返回各模型的回测指标（MAE / MAPE / RMSE）与未来 7 天预测曲线，按 MAPE 升序排列：

```json
{
  "code": 200,
  "goodsId": 4,
  "bestModel": "ARIMA",
  "count": 6,
  "predictionCount": 42,
  "models": [
    {
      "modelName": "ARIMA",
      "mae": 142.35,
      "mape": 1.5071,
      "rmse": 168.02,
      "isBest": true,
      "trainSize": 450,
      "testSize": 14,
      "predictions": [
        {"forecastDate": "2026-12-03", "forecastPrice": 9465.92, "modelName": "ARIMA"}
      ]
    }
  ]
}
```

> 指标说明：MAPE（平均绝对百分比误差）是选优主指标，跨品种可比；MAE 与价格同单位；RMSE 对大误差更敏感。
> 当前参与对比的模型：`Naive_last` / `Naive_ma7`（基线）、`ARIMA`、`HoltWinters`、`XGBoost`（仅价格特征）、`XGBoost_exog`（含量仓特征）、`XGBoost_ext`（量仓+天气+大盘，全因子），`Prophet` 在 cmdstan 后端可用时自动加入。

## 八、外部影响因子

### 18. 因子时间序列

`GET /api/factor?goodsId=34&type=weather&days=90`

`type` 取值：`weather`（主产区天气）/ `inventory`（交易所库存）/ `index`（大盘指数）。

```json
{
  "code": 200,
  "goodsId": 34,
  "type": "weather",
  "count": 90,
  "unit": "℃ / mm",
  "meta": "吉林长春·玉米主产区",
  "list": [
    { "date": "2026-12-01", "temperature": -3.5, "precipitation": 0.0 }
  ]
}
```

不同 type 的字段名：

| type | 字段 |
|------|------|
| weather | `temperature`（日均温 ℃）、`precipitation`（降水 mm） |
| inventory | `inventory`（仓单量 手）、`change`（当日增减） |
| index | `close`（收盘点位）、`changePct`（日涨跌幅 %） |

边界：`days <= 0` 返回 `code=400`。

### 19. 市场情报摘要

`GET /api/factor/intel?goodsId=34`

```json
{
  "code": 200,
  "goodsId": 34,
  "weather": {
    "available": true,
    "region": "吉林长春·玉米主产区",
    "date": "2026-12-03",
    "temperature": -1.8,
    "precipitation": 0.0,
    "avgTemp7d": -1.80,
    "precip7d": 2.70,
    "forecastDays": 15,
    "summary": "近 7 日均温 -1.80℃，累计降水 2.70mm"
  },
  "inventory": {
    "available": true,
    "inventory": 91169.0,
    "change": -600.0,
    "changePct30d": -23.63,
    "zeroNow": false,
    "summary": "近 30 天库存累计下降 23.63%，供给端偏紧，对价格形成支撑"
  },
  "index": {
    "available": true,
    "close": 3664.021,
    "changePct": -0.1018,
    "changePct7d": 5.34,
    "summary": "近 7 日大盘累计上涨 5.34%，市场风险偏好回升"
  }
}
```

说明：
- 天气的 `date` 是**当前观测日**，`forecastDays` 表示还有多少天预报（预报会直接用于实时预测）。
- 库存 `zeroNow=true` 表示当前仓单为 0（已注销），此时不出 `changePct30d`，避免出现误导性的 -100%。
- 各因子 `available=false` 时带 `message` 说明原因，前端据此展示占位提示。

### 20. 实时新闻（实时服务 8001）

`GET http://localhost:8001/intel/news?goods_id=34`

新闻无历史存档，**不参与模型训练**，仅供「市场情报」页展示。

```json
{
  "code": 200,
  "keyword": "玉米",
  "count": 8,
  "list": [
    {
      "title": "玉米主力合约收涨0.79%",
      "content": "21财经12月3日电……",
      "publishTime": "2026-12-03 15:42:00",
      "source": "南方财经网",
      "url": "http://finance.eastmoney.com/..."
    }
  ]
}
```

### 21. 因子贡献度（实时服务 8001）

`GET http://localhost:8001/model/importance?goods_id=34`

现场训练一次全因子 XGBoost 并返回特征重要性，用于回答「模型到底更依赖价格历史还是外部因素」。

```json
{
  "code": 200,
  "goods_id": 34,
  "groups": ["vol", "weather", "idx"],
  "items": [
    { "feature": "lag1", "label": "前1日价格", "importance": 0.3507 },
    { "feature": "ma7", "label": "7日均线", "importance": 0.3330 }
  ],
  "groupSummary": { "price": 0.9582, "volume": 0.0296, "weather": 0.0073, "index": 0.0049 }
}
```

> `groupSummary` 的四个键：`price`（价格自身）、`volume`（量仓）、`weather`（天气）、`index`（大盘）。
