<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick, computed } from 'vue'
import * as echarts from 'echarts'
import { backend, realtime, factorApi } from '../api'
import { ElMessage } from 'element-plus'

const goodsList = ref([])
const selectedGoods = ref(null)
const chartRef = ref(null)
const compareChartRef = ref(null)
const realtimeChartRef = ref(null)
const loading = ref(false)
let chart = null
let compareChart = null
let realtimeChart = null

const realtimeResult = ref(null)
// 多模型对比数据：{bestModel, models:[{modelName, mae, mape, rmse, isBest, predictions}]}
const compareData = ref(null)

const bestModel = computed(() => compareData.value?.bestModel || '—')

// 表格数据（后端已按 MAPE 升序返回）
const evalRows = computed(() => {
  if (!compareData.value?.models) return []
  return compareData.value.models.map((m) => ({
    modelName: m.modelName,
    mape: m.mape,
    mae: m.mae,
    rmse: m.rmse,
    isBest: m.isBest,
  }))
})

// 只加载"期货农产品"分类（categoryId=5）的商品
async function loadGoods() {
  try {
    const resp = await backend.get('/api/goods')
    goodsList.value = resp.data.filter((g) => g.categoryId === 5)
    if (goodsList.value.length) {
      selectedGoods.value = goodsList.value[0].id
      loadForecast()
    }
  } catch (e) {
    ElMessage.error('加载商品列表失败')
  }
}

async function loadForecast() {
  if (!selectedGoods.value) return
  // 切换商品时清掉上一次的实时预测结果，避免张冠李戴
  realtimeResult.value = null
  await Promise.all([loadOffline(), loadCompare()])
  loadImportance()
}

// ===== 因子贡献度：模型在预测时更依赖哪些信息 =====
const importance = ref(null)
const importanceLoading = ref(false)

const GROUP_LABELS = {
  price: '价格自身历史',
  volume: '成交量/持仓',
  weather: '主产区天气',
  index: '大盘情绪',
}
const GROUP_COLORS = {
  price: '#4d8fef',
  volume: '#5bb98c',
  weather: '#e8833a',
  index: '#8b7cf6',
}

const importanceRows = computed(() => {
  const g = importance.value?.groupSummary
  if (!g) return []
  return Object.keys(GROUP_LABELS)
    .filter((k) => g[k] !== undefined)
    .map((k) => ({
      key: k,
      label: GROUP_LABELS[k],
      color: GROUP_COLORS[k],
      percent: Number((g[k] * 100).toFixed(1)),
    }))
    .sort((a, b) => b.percent - a.percent)
})

async function loadImportance() {
  if (!selectedGoods.value) return
  importanceLoading.value = true
  importance.value = null
  try {
    const resp = await factorApi.importance(selectedGoods.value)
    if (resp.data?.code === 200) {
      importance.value = resp.data
    }
  } catch (e) {
    importance.value = null
  } finally {
    importanceLoading.value = false
  }
}

async function loadOffline() {
  try {
    const resp = await backend.get('/api/forecast', {
      params: { goodsId: selectedGoods.value },
    })
    renderOfflineChart(resp.data)
  } catch (e) {
    ElMessage.error('加载离线预测失败')
  }
}

async function loadCompare() {
  try {
    const resp = await backend.get('/api/forecast/compare', {
      params: { goodsId: selectedGoods.value },
    })
    compareData.value = resp.data
    await nextTick()
    renderCompareChart(resp.data)
  } catch (e) {
    ElMessage.error('加载多模型对比失败')
  }
}

/**
 * 按数据范围计算带边距的 Y 轴上下界
 * 比 ECharts 的 scale:true 更可控（预测值常常几乎是一条水平线，scale 会退化成从 0 开始）
 */
function yRange(values) {
  const nums = values.filter((v) => v !== null && v !== undefined && !Number.isNaN(Number(v))).map(Number)
  if (!nums.length) return {}
  const min = Math.min(...nums)
  const max = Math.max(...nums)
  // 边距取跨度的 15%；跨度为 0 时取价格的 1%（至少 1），避免上下界重合
  const span = max - min > 0 ? max - min : Math.max(Math.abs(max) * 0.01, 1)
  let lo = min - span * 0.15
  let hi = max + span * 0.15
  // 把边界对齐到「好看的步长」，避免出现 9560.58 这种零碎刻度
  const rough = (hi - lo) / 4
  const mag = Math.pow(10, Math.floor(Math.log10(rough)))
  const norm = rough / mag
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag
  lo = Math.floor(lo / step) * step
  hi = Math.ceil(hi / step) * step
  return { min: Number(lo.toFixed(2)), max: Number(hi.toFixed(2)) }
}

function renderOfflineChart(data) {
  if (!chart && chartRef.value) {
    chart = echarts.init(chartRef.value)
  }
  if (!chart) return

  if (!data || !data.length) {
    chart.clear()
    chart.setOption({
      title: { text: '该商品暂无预测数据', left: 'center', top: 'middle', textStyle: { fontSize: 14, color: '#999' } },
    })
    return
  }

  const dates = data.map((f) => f.forecastDate)
  const prices = data.map((f) => Number(f.forecastPrice))

  chart.setOption(
    {
      title: { text: `离线预测（${data[0].modelName || '最优模型'}）`, left: 'center', textStyle: { fontSize: 14, color: '#333' } },
      tooltip: { trigger: 'axis' },
      grid: { left: 60, right: 30, top: 50, bottom: 40 },
      xAxis: { type: 'category', data: dates, axisLine: { lineStyle: { color: '#e5e5e5' } } },
      yAxis: { type: 'value', name: '元/吨', ...yRange(prices), splitLine: { lineStyle: { color: '#f0f0f0' } } },
      series: [
        {
          name: '预测价格',
          type: 'line',
          data: prices,
          smooth: true,
          symbolSize: 6,
          itemStyle: { color: '#e6a23c' },
          areaStyle: { opacity: 0.12 },
        },
      ],
    },
    true,
  )
}

function renderCompareChart(data) {
  if (!compareChart && compareChartRef.value) {
    compareChart = echarts.init(compareChartRef.value)
  }
  if (!compareChart) return

  const models = data?.models || []
  if (!models.length) {
    compareChart.clear()
    compareChart.setOption({
      title: { text: '暂无多模型评估数据，请先运行 forecast_multi.py', left: 'center', top: 'middle', textStyle: { fontSize: 13, color: '#999' } },
    })
    return
  }

  // 日期并集（各模型预测日期理论一致，取并集更稳妥）
  const dateSet = new Set()
  models.forEach((m) => (m.predictions || []).forEach((p) => dateSet.add(p.forecastDate)))
  const dates = Array.from(dateSet).sort()

  const palette = ['#4d8fef', '#e6a23c', '#67c23a', '#f56c6c', '#909399', '#9b59b6']
  const series = models.map((m, idx) => {
    // 日期 -> 价格 映射，保证日期错位时也能对齐
    const map = {}
    ;(m.predictions || []).forEach((p) => (map[p.forecastDate] = Number(p.forecastPrice)))
    return {
      name: m.modelName + (m.isBest ? '（最优）' : ''),
      type: 'line',
      smooth: true,
      connectNulls: true,
      symbolSize: 5,
      data: dates.map((d) => (map[d] === undefined ? null : map[d])),
      itemStyle: { color: palette[idx % palette.length] },
      lineStyle: { width: m.isBest ? 2.6 : 1.4, type: m.isBest ? 'solid' : 'dashed' },
      z: m.isBest ? 10 : 1,
    }
  })

  compareChart.setOption(
    {
      title: { text: '多模型未来 7 天预测对比', left: 'center', top: 4, textStyle: { fontSize: 14, color: '#333' } },
      tooltip: { trigger: 'axis' },
      legend: { top: 32, textStyle: { fontSize: 12, color: '#666' } },
      grid: { left: 60, right: 30, top: 96, bottom: 40 },
      xAxis: { type: 'category', data: dates, axisLine: { lineStyle: { color: '#e5e5e5' } } },
      yAxis: {
        type: 'value',
        name: '元/吨',
        ...yRange(models.flatMap((m) => (m.predictions || []).map((p) => Number(p.forecastPrice)))),
        splitLine: { lineStyle: { color: '#f0f0f0' } },
      },
      series,
    },
    true,
  )
}

// 实时预测：直接调用实时预测服务(8001)，渲染成带置信区间的图
async function doRealtime() {
  if (!selectedGoods.value) return
  loading.value = true
  realtimeResult.value = null
  try {
    const resp = await realtime.get('/realtime/forecast', {
      params: { goods_id: selectedGoods.value, days: 7 },
    })
    const data = resp.data
    if (data.code !== 200) {
      realtimeResult.value = { reply: data.message || '预测失败' }
      ElMessage.warning(data.message || '预测失败')
    } else {
      realtimeResult.value = { reply: formatRealtime(data) }
      // 等 v-if 的实时预测卡片挂载到 DOM 后再初始化图表
      await nextTick()
      renderRealtimeChart(data)
      ElMessage.success('实时预测完成')
    }
  } catch (e) {
    realtimeResult.value = { reply: '实时预测失败，请确认实时预测服务(8001)已启动' }
    ElMessage.error('实时预测失败，请确认实时预测服务(8001)已启动')
  } finally {
    loading.value = false
  }
}

function formatRealtime(data) {
  const lines = []
  // 与离线预测同一口径：显示本品种的回测最优模型及其 MAPE
  const mapeTxt =
    data.model_mape === null || data.model_mape === undefined
      ? ''
      : `，回测 MAPE ${Number(data.model_mape).toFixed(2)}%`
  lines.push(`模型：${data.model}（本品种回测最优${mapeTxt}）`)
  lines.push(`当前价：${data.current_price} 元/吨（${data.current_date}）`)
  lines.push(`月度变化率：${data.change_rate}%，阈值：${data.threshold}%`)
  if (data.near_alert) {
    lines.push('⚠️ 变化率接近告警阈值，建议关注')
  }
  lines.push(`未来 ${data.predictions.length} 天预测：`)
  for (const p of data.predictions) {
    lines.push(`  ${p.date}  预测 ${p.price}  [${p.lower} ~ ${p.upper}]`)
  }
  return lines.join('\n')
}

function renderRealtimeChart(data) {
  if (!realtimeChart && realtimeChartRef.value) {
    realtimeChart = echarts.init(realtimeChartRef.value)
  }
  if (!realtimeChart) return

  const dates = data.predictions.map((p) => p.date)
  const prices = data.predictions.map((p) => Number(p.price))
  const lowers = data.predictions.map((p) => Number(p.lower))
  const uppers = data.predictions.map((p) => Number(p.upper))

  realtimeChart.setOption(
    {
      title: { text: '实时预测（含 95% 置信区间）', left: 'center', top: 4, textStyle: { fontSize: 13, color: '#333' } },
      tooltip: { trigger: 'axis' },
      legend: { top: 30, textStyle: { fontSize: 12, color: '#666' } },
      grid: { left: 60, right: 30, top: 84, bottom: 40 },
      xAxis: { type: 'category', data: dates, axisLine: { lineStyle: { color: '#e5e5e5' } } },
      yAxis: {
        type: 'value',
        name: '元/吨',
        ...yRange([...lowers, ...uppers, ...prices]),
        splitLine: { lineStyle: { color: '#f0f0f0' } },
      },
      series: [
        { name: '预测价', type: 'line', data: prices, smooth: true, itemStyle: { color: '#4d8fef' } },
        { name: '下界', type: 'line', data: lowers, smooth: true, lineStyle: { type: 'dashed' }, itemStyle: { color: '#67c23a' } },
        { name: '上界', type: 'line', data: uppers, smooth: true, lineStyle: { type: 'dashed' }, itemStyle: { color: '#e6a23c' } },
      ],
    },
    true,
  )
}

function fmtNum(v, digits = 2) {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  return Number.isNaN(n) ? '—' : n.toFixed(digits)
}

// ===== 系统实际表现：来自 forecast_history 台账里「已经到期」的预测 =====
// 与上面多模型对比表的区别：表格里的 MAPE 是回测推演值，
// 这里是系统当时真的给出过的预测，事后和真实行情逐日对出来的误差。
const accuracy = ref(null)
const accLoading = ref(false)
const accTrendRef = ref(null)
const accHorizonRef = ref(null)
let accTrend = null
let accHorizon = null

const accSummary = computed(() => accuracy.value?.summary || {})
const accBaseline = computed(() => accuracy.value?.baseline || null)
const accGoods = computed(() => accuracy.value?.byGoods || [])
const accHasData = computed(() => (accSummary.value.samples || 0) > 0)

const fmtAccDate = (v) => {
  // 后端 LocalDate 序列化后形如 "2026-11-12T16:00:00.000Z"，
  // 直接取字符串的月日，不要走 new Date()——那会按本地时区再偏移一天
  const s = String(v)
  if (s.length >= 10 && s[4] === '-') return s.slice(5, 10)
  const d = new Date(v)
  if (Number.isNaN(d.getTime())) return s
  return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

async function loadAccuracy() {
  accLoading.value = true
  try {
    const resp = await backend.get('/api/forecast/accuracy', { params: { days: 30 } })
    accuracy.value = resp.data
    await nextTick()
    renderAccuracy()
  } catch (e) {
    // 台账尚未积累数据时静默降级，不影响主流程
    accuracy.value = null
  } finally {
    accLoading.value = false
  }
}

function renderAccuracy() {
  const d = accuracy.value
  if (!d) return

  if (d.byDate?.length && accTrendRef.value) {
    if (!accTrend) accTrend = echarts.init(accTrendRef.value)
    accTrend.setOption({
      tooltip: { trigger: 'axis' },
      grid: { left: 46, right: 16, top: 30, bottom: 26 },
      xAxis: {
        type: 'category',
        data: d.byDate.map((x) => fmtAccDate(x.issueDate)),
        axisLabel: { fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        name: 'APE%',
        nameTextStyle: { fontSize: 11 },
        axisLabel: { fontSize: 11 },
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
      },
      series: [{
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: d.byDate.map((x) => x.avgApe),
        lineStyle: { width: 2 },
        areaStyle: { opacity: 0.12 },
      }],
    })
  }

  if (d.byHorizon?.length && accHorizonRef.value) {
    if (!accHorizon) accHorizon = echarts.init(accHorizonRef.value)
    accHorizon.setOption({
      tooltip: { trigger: 'axis' },
      grid: { left: 46, right: 16, top: 30, bottom: 26 },
      xAxis: {
        type: 'category',
        data: d.byHorizon.map((x) => `+${x.horizon}天`),
        axisLabel: { fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        name: 'APE%',
        nameTextStyle: { fontSize: 11 },
        axisLabel: { fontSize: 11 },
        splitLine: { lineStyle: { type: 'dashed', opacity: 0.4 } },
      },
      series: [{
        type: 'bar',
        data: d.byHorizon.map((x) => x.avgApe),
        barWidth: '52%',
        itemStyle: { borderRadius: [3, 3, 0, 0] },
      }],
    })
  }
}

function resize() {
  chart && chart.resize()
  compareChart && compareChart.resize()
  realtimeChart && realtimeChart.resize()
  accTrend && accTrend.resize()
  accHorizon && accHorizon.resize()
}

onMounted(() => {
  loadGoods()
  loadAccuracy()
  window.addEventListener('resize', resize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  chart && chart.dispose()
  compareChart && compareChart.dispose()
  realtimeChart && realtimeChart.dispose()
  accTrend && accTrend.dispose()
  accHorizon && accHorizon.dispose()
})
</script>

<template>
  <div class="page-shell">
    <div class="page-head">
      <div class="page-head-left">
        <h2 class="page-title">价格预测</h2>
        <span class="page-desc">多模型回测对比自动选优，支持现场实时训练</span>
      </div>
    </div>

    <div class="toolbar">
      <div class="controls">
        <span class="label">商品</span>
        <el-select
          v-model="selectedGoods"
          @change="loadForecast"
          placeholder="选择商品"
          style="width: 160px"
        >
          <el-option
            v-for="g in goodsList"
            :key="g.id"
            :label="g.goodsName"
            :value="g.id"
          />
        </el-select>
        <el-button
          type="primary"
          style="margin-left: 24px"
          :loading="loading"
          @click="doRealtime"
        >实时预测</el-button>
        <span class="hint">当前最优模型：<b>{{ bestModel }}</b></span>
      </div>
    </div>

    <div class="chart-card">
      <div ref="chartRef" class="chart"></div>
    </div>

    <div class="chart-card">
      <div class="card-title">多模型对比（留出法回测，MAPE 越小越准）</div>
      <div ref="compareChartRef" class="chart" style="height: 360px"></div>

      <el-table :data="evalRows" size="small" style="margin-top: 8px">
        <el-table-column prop="modelName" label="模型" min-width="150">
          <template #default="{ row }">
            <span>{{ row.modelName }}</span>
            <el-tag v-if="row.isBest" type="success" size="small" effect="light" style="margin-left: 8px">最优</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="MAPE(%)" width="120">
          <template #default="{ row }">{{ fmtNum(row.mape) }}</template>
        </el-table-column>
        <el-table-column label="MAE" width="120">
          <template #default="{ row }">{{ fmtNum(row.mae) }}</template>
        </el-table-column>
        <el-table-column label="RMSE" width="120">
          <template #default="{ row }">{{ fmtNum(row.rmse) }}</template>
        </el-table-column>
        <el-table-column label="说明" min-width="220">
          <template #default="{ row }">
            <span v-if="String(row.modelName).startsWith('Naive')" class="tip">基线模型（不预测趋势，用作下限参照）</span>
            <span v-else-if="row.modelName === 'XGBoost_ext'" class="tip">XGBoost + 量仓 + 天气 + 大盘（全因子）</span>
            <span v-else-if="row.modelName === 'XGBoost_basis'" class="tip">XGBoost + 现货基差（仅部分品种有现货报价）</span>
            <span v-else-if="row.modelName === 'XGBoost_exog'" class="tip">XGBoost + 成交量/持仓量特征</span>
            <span v-else-if="row.modelName === 'XGBoost'" class="tip">XGBoost（仅价格特征）</span>
            <span v-else-if="row.modelName === 'HoltWinters'" class="tip">指数平滑（趋势 + 周季节性）</span>
            <span v-else-if="row.modelName === 'ARIMA'" class="tip">经典时间序列，自动定阶</span>
            <span v-else class="tip">—</span>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="chart-card">
      <div class="card-title">
        模型参考了哪些因子
        <span class="card-sub">训练全因子 XGBoost 时，各类信息对预测的贡献占比</span>
      </div>
      <div v-loading="importanceLoading" class="importance-box">
        <template v-if="importanceRows.length">
          <div v-for="row in importanceRows" :key="row.key" class="imp-row">
            <span class="imp-label">{{ row.label }}</span>
            <div class="imp-bar">
              <div class="imp-fill" :style="{ width: row.percent + '%', background: row.color }"></div>
            </div>
            <span class="imp-value">{{ row.percent }}%</span>
          </div>
          <div class="imp-note">
            「价格自身历史」占比越高，说明该品种短期走势越接近随机游走，外部因子能补充的信息越有限。
            这也是为什么本项目保留基线模型做对照——它能让「模型是否真的有效」变得可验证。
          </div>
        </template>
        <div v-else-if="!importanceLoading" class="imp-empty">暂无贡献度数据</div>
      </div>
    </div>

    <div class="chart-card">
      <div class="card-title">
        系统实际表现
        <span class="card-sub">近 30 天已到期的真实预测 vs 真实行情，不是回测推演值</span>
      </div>

      <div v-if="accHasData">
        <div class="acc-metrics">
          <div class="acc-metric">
            <span class="acc-label">平均误差 APE</span>
            <b class="acc-value">{{ fmtNum(accSummary.avgApe) }}%</b>
          </div>
          <div class="acc-metric">
            <span class="acc-label">方向命中率</span>
            <b class="acc-value">{{ accSummary.hitRate != null ? accSummary.hitRate + '%' : '—' }}</b>
          </div>
          <div class="acc-metric">
            <span class="acc-label">最大单笔误差</span>
            <b class="acc-value">{{ fmtNum(accSummary.maxApe) }}%</b>
          </div>
          <div class="acc-metric">
            <span class="acc-label">有效样本</span>
            <b class="acc-value">{{ accSummary.samples }}</b>
          </div>
        </div>

        <div v-if="accBaseline" class="acc-note">
          同期「直接拿最新价当预测」的基线误差为 {{ fmtNum(accBaseline.avgApe) }}%。
          两者差距很小，这本身就是 7 天尺度下农产品价格接近随机游走的证据，
          也是本项目必须引入天气、库存、大盘等外部因子的原因。
        </div>

        <div class="acc-charts">
          <div class="acc-chart-block">
            <div class="acc-chart-title">误差随预测发出日期的变化</div>
            <div ref="accTrendRef" class="chart" style="height: 220px"></div>
          </div>
          <div class="acc-chart-block">
            <div class="acc-chart-title">误差随预测步长的衰减</div>
            <div ref="accHorizonRef" class="chart" style="height: 220px"></div>
          </div>
        </div>

        <el-table :data="accGoods" size="small" max-height="260" style="margin-top: 12px">
          <el-table-column prop="goodsName" label="商品" width="120" />
          <el-table-column label="平均误差(%)" width="130">
            <template #default="{ row }">{{ fmtNum(row.avgApe) }}</template>
          </el-table-column>
          <el-table-column label="方向命中率" width="130">
            <template #default="{ row }">{{ row.hitRate != null ? row.hitRate + '%' : '—' }}</template>
          </el-table-column>
          <el-table-column prop="samples" label="样本数" width="110" />
        </el-table>
      </div>

      <div v-else-if="!accLoading" class="imp-empty">
        暂无已到期的预测记录。系统每天运行后会自动累积，一周左右即可看到统计结果。
      </div>
    </div>

    <div class="chart-card" v-if="realtimeResult">
      <div class="card-title">实时预测结果</div>
      <div ref="realtimeChartRef" class="chart" style="height: 300px"></div>
      <div class="realtime-result">{{ realtimeResult.reply }}</div>
    </div>
  </div>
</template>

<style scoped>
.toolbar {
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 10px;
  padding: 16px 20px;
}
.controls {
  display: flex;
  align-items: center;
}
.label {
  color: #666;
  font-size: 14px;
  margin-right: 8px;
  white-space: nowrap;
  flex-shrink: 0;
}
.hint {
  margin-left: 20px;
  font-size: 13px;
  color: #888;
}
.hint b {
  color: #4d8fef;
}
.chart {
  width: 100%;
  height: 420px;
}
/* ===== 系统实际表现 ===== */
.acc-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 14px 0;
}
.acc-metric {
  background: #f7f8fa;
  border-radius: 8px;
  padding: 12px 16px;
}
.acc-label {
  display: block;
  font-size: 12px;
  color: #888;
  margin-bottom: 6px;
}
.acc-value {
  font-size: 20px;
  font-weight: 500;
  color: #303133;
}
.acc-note {
  font-size: 12px;
  color: #909399;
  line-height: 1.7;
  background: #fafafa;
  padding: 10px 14px;
  border-radius: 6px;
  margin-bottom: 14px;
}
.acc-charts {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 12px;
}
.acc-chart-title {
  font-size: 13px;
  color: #666;
  margin-bottom: 4px;
}

.chart-card {
  margin-top: 16px;
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 10px;
  padding: 20px;
}
.card-title {
  font-size: 14px;
  font-weight: 500;
  color: #333;
  margin-bottom: 12px;
}
.tip {
  color: #999;
  font-size: 12px;
}
.card-sub {
  font-size: 12px;
  color: #a8a8a8;
  font-weight: 400;
  margin-left: 10px;
}

/* 因子贡献度 */
.importance-box {
  min-height: 60px;
}
.imp-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.imp-label {
  width: 110px;
  flex-shrink: 0;
  font-size: 13px;
  color: #555;
}
.imp-bar {
  flex: 1;
  height: 10px;
  background: #f2f4f7;
  border-radius: 5px;
  overflow: hidden;
}
.imp-fill {
  height: 100%;
  border-radius: 5px;
  transition: width 0.6s ease;
}
.imp-value {
  width: 56px;
  text-align: right;
  flex-shrink: 0;
  font-size: 13px;
  color: #333;
  font-variant-numeric: tabular-nums;
}
.imp-note {
  margin-top: 6px;
  font-size: 12px;
  color: #9aa0a6;
  line-height: 1.7;
  padding-top: 10px;
  border-top: 1px dashed #f0f0f0;
}
.imp-empty {
  color: #bbb;
  font-size: 13px;
  padding: 16px 0;
}
.realtime-result {
  white-space: pre-wrap;
  line-height: 1.8;
  padding: 12px 16px;
  background: #f7f8fa;
  border-radius: 8px;
  margin-top: 12px;
  font-size: 13px;
  color: #555;
}
</style>
