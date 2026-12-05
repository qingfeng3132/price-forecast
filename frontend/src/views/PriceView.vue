<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import * as echarts from 'echarts'
import { backend, factorApi } from '../api'
import { ElMessage } from 'element-plus'

const goodsList = ref([])
const selectedGoods = ref(null)
const days = ref(30)
const chartRef = ref(null)
let chart = null

// 叠加的外部因子：'' 表示不叠加
const overlayType = ref('')
const overlayOptions = [
  { label: '不叠加', value: '' },
  { label: '主产区天气', value: 'weather' },
  { label: '交易所库存', value: 'inventory' },
  { label: '大盘指数', value: 'index' },
]

// 各因子的展示配置（右轴单位与配色）
const OVERLAY_META = {
  weather: { name: '日均温', unit: '℃', color: '#e8833a', field: 'temperature' },
  inventory: { name: '库存', unit: '手', color: '#7a5af8', field: 'inventory' },
  index: { name: '上证指数', unit: '点', color: '#3f9c52', field: 'close' },
}

// 统计信息
const stats = ref(null)

// 统计卡片（用 computed 从 stats 生成）
const statCards = computed(() => {
  if (!stats.value || stats.value.code !== 200 || stats.value.count === 0) {
    return []
  }
  const fmt = (v) => (v === null || v === undefined ? '—' : Number(v).toFixed(2))
  const range =
    stats.value.rangePercent === null || stats.value.rangePercent === undefined
      ? '—'
      : Number(stats.value.rangePercent).toFixed(2) + '%'
  return [
    { label: '均价', value: fmt(stats.value.avgPrice) },
    { label: '最高价', value: fmt(stats.value.maxPrice) },
    { label: '最低价', value: fmt(stats.value.minPrice) },
    { label: '波动幅度', value: range },
  ]
})

/** 把数据区间扩成「整齐刻度」，避免 9771 / 9044 这类零碎刻度
 *  nonNegative=true 时会把下界钳到 0（库存、指数等不会为负的指标） */
function niceRange(min, max, nonNegative = false) {
  const span = max - min
  if (!Number.isFinite(span) || span <= 0) {
    return { min, max, interval: undefined }
  }
  const rough = span / 4
  const mag = Math.pow(10, Math.floor(Math.log10(rough)))
  const norm = rough / mag
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag
  let niceMin = Math.floor(min / step) * step
  if (nonNegative && niceMin < 0) {
    niceMin = 0
  }
  return {
    min: niceMin,
    max: Math.ceil(max / step) * step,
    interval: step,
  }
}

async function loadGoods() {
  try {
    const resp = await backend.get('/api/goods')
    const all = resp.data
    goodsList.value = all.filter((g) => g.categoryId === 5)
    if (goodsList.value.length) {
      selectedGoods.value = goodsList.value[0].id
      loadData()
    }
  } catch (e) {
    ElMessage.error('加载商品列表失败，请确认后端(8080)已启动')
  }
}

async function loadData() {
  if (!selectedGoods.value) return
  try {
    const end = new Date()
    const start = new Date()
    start.setDate(start.getDate() - days.value)
    // 本地时间格式化（避免 toISOString 的 UTC 时区偏移）
    const fmt = (d) => {
      const y = d.getFullYear()
      const m = String(d.getMonth() + 1).padStart(2, '0')
      const day = String(d.getDate()).padStart(2, '0')
      return `${y}-${m}-${day}`
    }

    const priceResp = await backend.get('/api/price', {
      params: {
        goodsId: selectedGoods.value,
        startDate: fmt(start),
        endDate: fmt(end),
      },
    })

    const statsResp = await backend.get('/api/price/stats', {
      params: { goodsId: selectedGoods.value, days: days.value },
    })
    stats.value = statsResp.data

    // 叠加因子：选了才拉，失败不影响主图
    let overlayRows = []
    if (overlayType.value) {
      try {
        const fr = await factorApi.series(selectedGoods.value, overlayType.value, days.value)
        overlayRows = fr.data?.list || []
      } catch (e) {
        overlayRows = []
      }
    }

    renderChart(priceResp.data, overlayRows)
  } catch (e) {
    ElMessage.error('加载数据失败：' + (e.message || ''))
  }
}

function renderChart(data, overlayRows = []) {
  if (!chart && chartRef.value) {
    chart = echarts.init(chartRef.value)
  }
  if (!chart) return

  const dates = data.map((p) => p.priceDate)
  const prices = data.map((p) => Number(p.price))

  // 价格自身 Y 轴范围（贴合数据，不从 0 起，刻度取整）
  const pPad = prices.length ? Math.max((Math.max(...prices) - Math.min(...prices)) * 0.12, 1) : 1
  const pRaw = prices.length
    ? { min: Math.min(...prices) - pPad, max: Math.max(...prices) + pPad }
    : { min: 0, max: 100 }
  const pNice = niceRange(pRaw.min, pRaw.max)

  const series = [
    {
      name: '价格',
      type: 'line',
      data: prices,
      smooth: true,
      symbol: 'none',
      lineStyle: { width: 2, color: '#4d8fef' },
      areaStyle: {
        color: {
          type: 'linear',
          x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [
            { offset: 0, color: 'rgba(77,143,239,0.18)' },
            { offset: 1, color: 'rgba(77,143,239,0)' },
          ],
        },
      },
      itemStyle: { color: '#4d8fef' },
    },
  ]

  const yAxis = [
    {
      type: 'value',
      name: '元/吨',
      min: pNice.min,
      max: pNice.max,
      interval: pNice.interval,
      nameTextStyle: { color: '#999', fontSize: 11 },
      axisLabel: { color: '#999' },
      splitLine: { lineStyle: { color: '#f2f2f2' } },
    },
  ]

  // 叠加外部因子：按日期对齐到价格序列（对不上的日期留空，不断线）
  if (overlayType.value && overlayRows.length) {
    const meta = OVERLAY_META[overlayType.value]
    const byDate = new Map()
    for (const row of overlayRows) {
      byDate.set(String(row.date).slice(0, 10), row)
    }
    const overlayValues = data.map((p) => {
      const hit = byDate.get(String(p.priceDate).slice(0, 10))
      if (!hit) return null
      const v = hit[meta.field]
      return v === null || v === undefined ? null : Number(v)
    })

    const valid = overlayValues.filter((v) => v !== null && !Number.isNaN(v))
    let oNice = { min: null, max: null, interval: undefined }
    if (valid.length) {
      const lo = Math.min(...valid)
      const hi = Math.max(...valid)
      const padO = Math.max((hi - lo) * 0.15, 1)
      // 库存与指数不会为负，温度可以为负
      oNice = niceRange(lo - padO, hi + padO, overlayType.value !== 'weather')
    }

    yAxis.push({
      type: 'value',
      name: meta.unit,
      min: oNice.min,
      max: oNice.max,
      interval: oNice.interval,
      position: 'right',
      nameTextStyle: { color: meta.color, fontSize: 11 },
      axisLabel: { color: meta.color },
      splitLine: { show: false },
    })

    series.push({
      name: meta.name,
      type: 'line',
      yAxisIndex: 1,
      data: overlayValues,
      smooth: true,
      symbol: 'none',
      connectNulls: true,
      lineStyle: { width: 1.6, color: meta.color, type: 'dashed' },
      itemStyle: { color: meta.color },
    })
  }

  chart.setOption(
    {
      tooltip: { trigger: 'axis' },
      legend: { top: 2, left: 'center', textStyle: { fontSize: 12, color: '#666' }, itemWidth: 14, itemHeight: 8 },
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: '#e5e5e5' } },
        axisLabel: { color: '#999' },
      },
      yAxis,
      series,
      grid: { left: 66, right: overlayType.value ? 70 : 24, top: 46, bottom: 62 },
      dataZoom: [{ type: 'inside' }, { type: 'slider', height: 18, bottom: 12 }],
    },
    true,
  )
}

function onGoodsChange() {
  loadData()
}

function onDaysChange() {
  loadData()
}

function resize() {
  chart && chart.resize()
}

onMounted(() => {
  loadGoods()
  window.addEventListener('resize', resize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  chart && chart.dispose()
})
</script>

<template>
  <div class="page-shell">
    <div class="page-head">
      <div class="page-head-left">
        <h2 class="page-title">价格趋势</h2>
        <span class="page-desc">单品种历史价格走势，可叠加天气 / 库存 / 大盘观察联动</span>
      </div>
    </div>

    <div class="toolbar">
      <div class="controls">
        <span class="label">商品</span>
        <el-select
          v-model="selectedGoods"
          @change="onGoodsChange"
          placeholder="选择商品"
          style="width: 150px"
        >
          <el-option
            v-for="g in goodsList"
            :key="g.id"
            :label="g.goodsName"
            :value="g.id"
          />
        </el-select>
        <span class="label" style="margin-left: 24px">时间范围</span>
        <el-select v-model="days" @change="onDaysChange" style="width: 140px">
          <el-option label="最近 7 天" :value="7" />
          <el-option label="最近 30 天" :value="30" />
          <el-option label="最近 90 天" :value="90" />
          <el-option label="最近 180 天" :value="180" />
        </el-select>
        <span class="label" style="margin-left: 24px">叠加因子</span>
        <el-select
          v-model="overlayType"
          @change="onDaysChange"
          style="width: 150px"
          placeholder="不叠加"
        >
          <el-option v-for="o in overlayOptions" :key="o.value" :label="o.label" :value="o.value" />
        </el-select>
        <span v-if="overlayType" class="overlay-tip">
          虚线为{{ overlayOptions.find((o) => o.value === overlayType)?.label }}，用于观察价格与外部因素是否同步
        </span>
      </div>
    </div>

    <div class="stat-row" v-if="statCards.length">
      <div class="stat-card" v-for="card in statCards" :key="card.label">
        <div class="stat-label">{{ card.label }}</div>
        <div class="stat-value">{{ card.value }}</div>
      </div>
    </div>

    <div class="chart-card">
      <div ref="chartRef" class="chart"></div>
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
  flex-wrap: wrap;
  gap: 4px 0;
}
.overlay-tip {
  margin-left: 12px;
  font-size: 12px;
  color: #a0a0a0;
}
.label {
  color: #666;
  font-size: 14px;
  margin-right: 8px;
  white-space: nowrap;
}
.chart {
  width: 100%;
  height: 440px;
}
.chart-card {
  margin-top: 16px;
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 10px;
  padding: 20px;
}
.stat-row {
  display: flex;
  gap: 16px;
  margin-top: 16px;
}
.stat-card {
  flex: 1;
  text-align: center;
  padding: 20px 10px;
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 10px;
}
.stat-label {
  color: #999;
  font-size: 13px;
}
.stat-value {
  font-size: 24px;
  font-weight: 500;
  color: #333;
  margin-top: 6px;
}
</style>
