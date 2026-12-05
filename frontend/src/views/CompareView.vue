<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import * as echarts from 'echarts'
import { backend } from '../api'
import { ElMessage } from 'element-plus'

const goodsList = ref([])
const selectedGoods = ref([])
const days = ref(30)
const chartRef = ref(null)
let chart = null

async function loadGoods() {
  try {
    const resp = await backend.get('/api/goods')
    const all = resp.data
    goodsList.value = all.filter((g) => g.categoryId === 5)
    // 默认选前 3 个
    if (goodsList.value.length) {
      selectedGoods.value = goodsList.value.slice(0, 3).map((g) => g.id)
      loadCompare()
    }
  } catch (e) {
    ElMessage.error('加载商品列表失败')
  }
}

async function loadCompare() {
  if (selectedGoods.value.length < 2) {
    ElMessage.warning('请至少选择 2 个商品进行对比')
    return
  }
  try {
    const resp = await backend.get('/api/price/compare', {
      params: {
        goodsIds: selectedGoods.value.join(','),
        days: days.value,
      },
    })
    renderChart(resp.data)
  } catch (e) {
    ElMessage.error('加载对比数据失败：' + (e.message || ''))
  }
}

function renderChart(data) {
  if (!chart && chartRef.value) {
    chart = echarts.init(chartRef.value)
  }
  if (!chart) return

  // 收集所有日期（取并集，作为 x 轴 category）
  const dateSet = new Set()
  data.forEach((item) => item.list.forEach((p) => dateSet.add(p.date)))
  const allDates = Array.from(dateSet).sort()

  const colors = ['#409eff', '#e6a23c', '#67c23a', '#f56c6c', '#909399', '#9b59b6']
  const series = data.map((item, idx) => {
    // 建立 date -> price 映射，按统一日期轴对齐
    const priceMap = {}
    item.list.forEach((p) => { priceMap[p.date] = Number(p.price) })
    return {
      name: item.goodsName,
      type: 'line',
      smooth: true,
      data: allDates.map((d) => priceMap[d] ?? null),
      itemStyle: { color: colors[idx % colors.length] },
      connectNulls: true,
    }
  })

  chart.setOption({
    title: { text: '多商品价格对比', left: 'center' },
    tooltip: { trigger: 'axis' },
    legend: { top: 30 },
    xAxis: { type: 'category', data: allDates },
    yAxis: { type: 'value', name: '元/吨' },
    series,
  })
}

function onChange() {
  loadCompare()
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
        <h2 class="page-title">多商品对比</h2>
        <span class="page-desc">选 2 个以上品种，对比同期价格走势与波动差异</span>
      </div>
    </div>

    <div class="toolbar">
      <div class="controls">
        <span class="label">选择商品（可多选）</span>
        <el-select
          v-model="selectedGoods"
          multiple
          collapse-tags
          @change="onChange"
          placeholder="选择商品"
          style="width: 400px"
        >
          <el-option
            v-for="g in goodsList"
            :key="g.id"
            :label="g.goodsName"
            :value="g.id"
          />
        </el-select>
        <span class="label" style="margin-left: 24px">时间范围</span>
        <el-select v-model="days" @change="onChange" style="width: 140px">
          <el-option label="最近 30 天" :value="30" />
          <el-option label="最近 90 天" :value="90" />
          <el-option label="最近 180 天" :value="180" />
        </el-select>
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
}
.label {
  color: #666;
  font-size: 14px;
  margin-right: 8px;
}
.chart {
  width: 100%;
  height: 480px;
}
.chart-card {
  margin-top: 16px;
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 10px;
  padding: 20px;
}
</style>
