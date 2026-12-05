<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick, computed } from 'vue'
import * as echarts from 'echarts'
import { backend, factorApi } from '../api'
import { ElMessage } from 'element-plus'

const goodsList = ref([])
const selectedGoods = ref(null)
const loading = ref(false)

// 情报数据
const intel = ref(null)          // { weather, inventory, index }
const news = ref([])             // 新闻列表
const importance = ref(null)     // 因子贡献度
const importanceLoading = ref(false)

const weatherChartRef = ref(null)
const importanceChartRef = ref(null)
let weatherChart = null
let importanceChart = null

const goodsName = computed(
  () => goodsList.value.find((g) => g.id === selectedGoods.value)?.goodsName || '',
)

// 天气小结的展示颜色（异常天气给个提示色）
const weatherTone = computed(() => {
  const w = intel.value?.weather
  if (!w?.available) return 'neutral'
  if (w.precip7d > 50) return 'warn'
  if (w.precip7d < 1) return 'warn'
  return 'normal'
})

const inventoryTone = computed(() => {
  const i = intel.value?.inventory
  if (!i?.available || i.changePct30d == null) return 'neutral'
  // 库存下降=供给偏紧（利好价格），库存上升=供给宽松
  return i.changePct30d < 0 ? 'up' : 'down'
})

async function loadGoods() {
  try {
    const resp = await backend.get('/api/goods')
    // 只保留期货农产品（categoryId=5），避免混入早期测试数据
    goodsList.value = resp.data.filter((g) => g.categoryId === 5)
    if (goodsList.value.length) {
      selectedGoods.value = goodsList.value[0].id
      await loadAll()
    }
  } catch (e) {
    ElMessage.error('加载商品列表失败，请确认后端(8080)已启动')
  }
}

async function loadAll() {
  if (!selectedGoods.value) return
  loading.value = true
  try {
    const [intelResp, newsResp] = await Promise.allSettled([
      factorApi.intel(selectedGoods.value),
      factorApi.news(selectedGoods.value),
    ])

    if (intelResp.status === 'fulfilled') {
      intel.value = intelResp.value.data
      await nextTick()
      renderWeatherChart()
    } else {
      intel.value = null
      ElMessage.warning('情报摘要加载失败')
    }

    if (newsResp.status === 'fulfilled') {
      news.value = newsResp.value.data?.list || []
    } else {
      news.value = []
    }

    // 因子贡献度需要现场训练一次，单独加载（较慢）
    loadImportance()
  } finally {
    loading.value = false
  }
}

async function loadImportance() {
  if (!selectedGoods.value) return
  importanceLoading.value = true
  importance.value = null
  try {
    const resp = await factorApi.importance(selectedGoods.value)
    if (resp.data?.code === 200) {
      importance.value = resp.data
      await nextTick()
      renderImportanceChart()
    }
  } catch (e) {
    // 贡献度是可选项，失败不打扰用户
    importance.value = null
  } finally {
    importanceLoading.value = false
  }
}

async function renderWeatherChart() {
  if (!weatherChartRef.value) return
  const resp = await factorApi.series(selectedGoods.value, 'weather', 30)
  const list = resp.data?.list || []
  if (!list.length) return

  if (!weatherChart) {
    weatherChart = echarts.init(weatherChartRef.value)
  }
  const dates = list.map((x) => String(x.date).slice(5))
  const temps = list.map((x) => x.temperature)
  const precips = list.map((x) => x.precipitation)

  const tNums = temps.filter((v) => v !== null && v !== undefined)
  const pad = tNums.length ? Math.max((Math.max(...tNums) - Math.min(...tNums)) * 0.2, 1) : 2
  const tMin = tNums.length ? Math.min(...tNums) - pad : -10
  const tMax = tNums.length ? Math.max(...tNums) + pad : 30

  weatherChart.setOption(
    {
      grid: { left: 46, right: 46, top: 34, bottom: 30 },
      tooltip: { trigger: 'axis' },
      legend: { top: 4, textStyle: { fontSize: 11, color: '#888' }, itemWidth: 12, itemHeight: 8 },
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: '#eee' } },
        axisLabel: { color: '#999', fontSize: 10 },
      },
      yAxis: [
        {
          type: 'value',
          name: '℃',
          min: Math.floor(tMin),
          max: Math.ceil(tMax),
          nameTextStyle: { color: '#999', fontSize: 10 },
          axisLabel: { color: '#999', fontSize: 10 },
          splitLine: { lineStyle: { color: '#f5f5f5' } },
        },
        {
          type: 'value',
          name: 'mm',
          nameTextStyle: { color: '#999', fontSize: 10 },
          axisLabel: { color: '#999', fontSize: 10 },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: '日均温',
          type: 'line',
          smooth: true,
          data: temps,
          symbol: 'none',
          lineStyle: { width: 2, color: '#e8833a' },
          areaStyle: {
            color: {
              type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: 'rgba(232,131,58,0.18)' },
                { offset: 1, color: 'rgba(232,131,58,0)' },
              ],
            },
          },
        },
        {
          name: '降水',
          type: 'bar',
          yAxisIndex: 1,
          data: precips,
          barWidth: '45%',
          itemStyle: { color: 'rgba(77,143,239,0.45)', borderRadius: [3, 3, 0, 0] },
        },
      ],
    },
    true,
  )
}

function renderImportanceChart() {
  if (!importanceChartRef.value || !importance.value) return
  if (!importanceChart) {
    importanceChart = echarts.init(importanceChartRef.value)
  }
  const g = importance.value.groupSummary || {}
  const nameMap = { price: '价格自身', volume: '成交量/持仓', weather: '主产区天气', index: '大盘情绪' }
  const order = ['price', 'volume', 'weather', 'index']
  const data = order
    .filter((k) => g[k] !== undefined)
    .map((k) => ({ name: nameMap[k], value: Number((g[k] * 100).toFixed(2)) }))
    .sort((a, b) => a.value - b.value)

  importanceChart.setOption(
    {
      grid: { left: 88, right: 60, top: 10, bottom: 10 },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: '{b}: {c}%' },
      xAxis: { type: 'value', max: 100, axisLabel: { color: '#999', fontSize: 10, formatter: '{value}%' }, splitLine: { lineStyle: { color: '#f5f5f5' } } },
      yAxis: {
        type: 'category',
        data: data.map((d) => d.name),
        axisLine: { lineStyle: { color: '#eee' } },
        axisLabel: { color: '#666', fontSize: 12 },
        axisTick: { show: false },
      },
      series: [
        {
          type: 'bar',
          data: data.map((d) => d.value),
          barWidth: 14,
          itemStyle: {
            borderRadius: [0, 4, 4, 0],
            color: (p) => {
              const colors = ['#cfd8e3', '#9ec5f0', '#6aa8e8', '#4d8fef']
              return colors[p.dataIndex % colors.length]
            },
          },
          label: { show: true, position: 'right', fontSize: 11, color: '#666', formatter: '{c}%' },
        },
      ],
    },
    true,
  )
}

function onGoodsChange() {
  loadAll()
}

function formatTime(t) {
  if (!t) return ''
  return String(t).slice(5, 16)
}

function handleResize() {
  weatherChart?.resize()
  importanceChart?.resize()
}

onMounted(() => {
  loadGoods()
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  weatherChart?.dispose()
  importanceChart?.dispose()
})
</script>

<template>
  <div class="page-shell">
    <!-- 顶部工具条 -->
    <div class="page-head">
      <div class="page-head-left">
        <h2 class="page-title">市场情报</h2>
        <span class="page-desc">影响 {{ goodsName || '该品种' }} 价格的外部因素</span>
      </div>
      <el-select
        v-model="selectedGoods"
        class="goods-select"
        placeholder="选择商品"
        @change="onGoodsChange"
        filterable
      >
        <el-option v-for="g in goodsList" :key="g.id" :label="g.goodsName" :value="g.id" />
      </el-select>
    </div>

    <div v-loading="loading" class="content">
      <!-- 三张情报卡片 -->
      <div class="card-row">
        <!-- 天气 -->
        <div class="info-card">
          <div class="card-top">
            <span class="card-icon weather">🌦</span>
            <span class="card-label">主产区天气</span>
          </div>
          <template v-if="intel?.weather?.available">
            <div class="card-value">
              {{ intel.weather.temperature }}<span class="unit">℃</span>
            </div>
            <div class="card-meta">{{ intel.weather.region }}</div>
            <div class="card-stat">
              近7日均温 {{ intel.weather.avgTemp7d }}℃ · 累计降水 {{ intel.weather.precip7d }}mm
            </div>
            <div class="card-note" :class="weatherTone">{{ intel.weather.summary }}</div>
            <div v-if="intel.weather.forecastNote" class="card-hint">
              {{ intel.weather.forecastNote }}
            </div>
          </template>
          <div v-else class="card-empty">{{ intel?.weather?.message || '暂无数据' }}</div>
        </div>

        <!-- 库存 -->
        <div class="info-card">
          <div class="card-top">
            <span class="card-icon inventory">📦</span>
            <span class="card-label">交易所库存</span>
          </div>
          <template v-if="intel?.inventory?.available">
            <div class="card-value" :class="{ muted: intel.inventory.zeroNow }">
              <template v-if="intel.inventory.zeroNow">仓单为 0</template>
              <template v-else>
                {{ Number(intel.inventory.inventory).toLocaleString() }}<span class="unit">手</span>
              </template>
            </div>
            <div class="card-meta">
              较昨日
              <span :class="intel.inventory.change < 0 ? 'down-text' : 'up-text'">
                {{ intel.inventory.change > 0 ? '+' : '' }}{{ intel.inventory.change }}
              </span>
            </div>
            <div class="card-stat">近30日变化 {{ intel.inventory.changePct30d }}%</div>
            <div class="card-note" :class="inventoryTone">{{ intel.inventory.summary }}</div>
          </template>
          <div v-else class="card-empty">{{ intel?.inventory?.message || '暂无数据' }}</div>
        </div>

        <!-- 大盘 -->
        <div class="info-card">
          <div class="card-top">
            <span class="card-icon index">📈</span>
            <span class="card-label">大盘情绪</span>
          </div>
          <template v-if="intel?.index?.available">
            <div class="card-value">
              {{ intel.index.close }}<span class="unit">点</span>
            </div>
            <div class="card-meta">
              当日
              <span :class="intel.index.changePct < 0 ? 'down-text' : 'up-text'">
                {{ intel.index.changePct > 0 ? '+' : '' }}{{ intel.index.changePct }}%
              </span>
            </div>
            <div class="card-stat">近7日累计 {{ intel.index.changePct7d }}%</div>
            <div class="card-note">{{ intel.index.summary }}</div>
          </template>
          <div v-else class="card-empty">{{ intel?.index?.message || '暂无数据' }}</div>
        </div>
      </div>

      <!-- 图表区 -->
      <div class="chart-row">
        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">近 30 天主产区天气</span>
            <span class="panel-hint">温度与降水如何影响产量预期</span>
          </div>
          <div ref="weatherChartRef" class="chart weather-chart"></div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">模型参考了哪些因子</span>
            <span class="panel-hint">训练时各因子信息的贡献占比</span>
          </div>
          <div v-loading="importanceLoading" class="chart importance-chart">
            <div v-if="!importance && !importanceLoading" class="chart-empty">
              暂无贡献度数据
            </div>
            <div ref="importanceChartRef" class="chart-inner"></div>
          </div>
        </div>
      </div>

      <!-- 新闻 -->
      <div class="panel news-panel">
        <div class="panel-head">
          <span class="panel-title">近期相关新闻</span>
          <span class="panel-hint">新闻不参与模型训练，仅作为理解价格波动的真实依据</span>
        </div>
        <div v-if="news.length" class="news-list">
          <a
            v-for="(n, i) in news"
            :key="i"
            class="news-item"
            :href="n.url"
            target="_blank"
            rel="noopener"
          >
            <div class="news-main">
              <div class="news-title">{{ n.title }}</div>
              <div class="news-content">{{ n.content }}</div>
            </div>
            <div class="news-meta">
              <span class="news-source">{{ n.source }}</span>
              <span class="news-time">{{ formatTime(n.publishTime) }}</span>
            </div>
          </a>
        </div>
        <div v-else class="chart-empty">暂无相关新闻</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.goods-select {
  width: 180px;
}

.content {
  min-height: 200px;
}

/* 卡片 */
.card-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}
.info-card {
  background: #fff;
  border: 1px solid #eee;
  border-radius: 12px;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  min-height: 190px;
}
.card-top {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.card-icon {
  font-size: 15px;
}
.card-label {
  font-size: 13px;
  color: #888;
}
.card-value {
  font-size: 28px;
  font-weight: 600;
  color: #1f2328;
  line-height: 1.2;
}
.card-value.muted {
  font-size: 20px;
  color: #8b949e;
  font-weight: 500;
  padding-top: 6px;
}
.unit {
  font-size: 13px;
  color: #999;
  margin-left: 4px;
  font-weight: 400;
}
.card-meta {
  font-size: 12px;
  color: #999;
  margin-top: 6px;
}
.card-stat {
  font-size: 12px;
  color: #666;
  margin-top: 8px;
}
.card-note {
  margin-top: 10px;
  font-size: 12.5px;
  line-height: 1.6;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f7f8fa;
  color: #555;
}
.card-note.warn {
  background: #fdf5ec;
  color: #b5711f;
}
.card-note.up {
  background: #f2f8f2;
  color: #3d7a45;
}
.card-note.down {
  background: #fdf3f3;
  color: #b04a4a;
}
.card-hint {
  font-size: 11.5px;
  color: #9aa7b8;
  margin-top: 8px;
}
.card-empty {
  color: #bbb;
  font-size: 13px;
  margin-top: 20px;
}
.up-text {
  color: #d9433f;
  font-weight: 500;
}
.down-text {
  color: #3f9c52;
  font-weight: 500;
}

/* 图表 */
.chart-row {
  display: grid;
  grid-template-columns: 1.35fr 1fr;
  gap: 16px;
  margin-top: 16px;
}
.panel {
  background: #fff;
  border: 1px solid #eee;
  border-radius: 12px;
  padding: 16px 18px;
}
.panel-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 10px;
}
.panel-title {
  font-size: 14px;
  font-weight: 500;
  color: #333;
}
.panel-hint {
  font-size: 12px;
  color: #a8a8a8;
}
.chart {
  width: 100%;
}
.weather-chart {
  height: 240px;
}
.importance-chart {
  height: 240px;
  position: relative;
}
.chart-inner {
  width: 100%;
  height: 100%;
}
.chart-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: #bbb;
  font-size: 13px;
}

/* 新闻 */
.news-panel {
  margin-top: 16px;
}
.news-list {
  display: flex;
  flex-direction: column;
}
.news-item {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 4px;
  border-bottom: 1px solid #f4f5f7;
  text-decoration: none;
  transition: background 0.15s;
}
.news-item:last-child {
  border-bottom: none;
}
.news-item:hover {
  background: #fafbfc;
}
.news-main {
  flex: 1;
  min-width: 0;
}
.news-title {
  font-size: 13.5px;
  color: #24292f;
  font-weight: 500;
  margin-bottom: 4px;
}
.news-content {
  font-size: 12.5px;
  color: #8b949e;
  line-height: 1.6;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.news-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
  flex-shrink: 0;
  font-size: 11.5px;
  color: #b0b0b0;
}
</style>
