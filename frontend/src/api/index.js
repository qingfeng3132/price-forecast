// API 统一封装：后端 8080 + Agent 对话 8002 + 实时预测 8001
// 地址支持通过 .env 覆盖（见 .env.example），默认回落到本机开发地址。
// 注意用 ?? 而不是 ||：容器部署时把地址设为空串，表示"走当前站点同源"，
// 由 Nginx 反向代理转发；若用 || 空串会被当成 falsy 而回落成本机地址。
import axios from 'axios'

const BACKEND_BASE = import.meta.env.VITE_BACKEND_BASE ?? 'http://localhost:8080'
const AGENT_BASE = import.meta.env.VITE_AGENT_BASE ?? 'http://localhost:8002'
const REALTIME_BASE = import.meta.env.VITE_REALTIME_BASE ?? 'http://localhost:8001'

// 后端 Java 服务
const backend = axios.create({
  baseURL: BACKEND_BASE,
  timeout: 15000,
})

// Agent 对话服务（大模型推理较慢，超时放宽）
const agent = axios.create({
  baseURL: AGENT_BASE,
  timeout: 60000,
})

// 实时预测服务（crawler/realtime_service.py，需现场训练模型）
const realtime = axios.create({
  baseURL: REALTIME_BASE,
  timeout: 60000,
})

// 外部影响因子（天气 / 库存 / 大盘指数）与市场情报
const factorApi = {
  /** 因子时间序列：type = weather | inventory | index */
  series: (goodsId, type = 'weather', days = 90) =>
    backend.get('/api/factor', { params: { goodsId, type, days } }),
  /** 市场情报摘要（天气/库存/大盘的最新值与趋势小结） */
  intel: (goodsId) => backend.get('/api/factor/intel', { params: { goodsId } }),
  /** 实时新闻（走实时服务，需要 akshare） */
  news: (goodsId) => realtime.get('/intel/news', { params: { goods_id: goodsId } }),
  /** 模型因子贡献度（走实时服务，需要现场训练一次） */
  importance: (goodsId) => realtime.get('/model/importance', { params: { goods_id: goodsId } }),
}

export { backend, agent, realtime, factorApi, BACKEND_BASE, AGENT_BASE, REALTIME_BASE }
