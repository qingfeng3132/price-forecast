<script setup>
import { ref, computed, onMounted } from 'vue'
import { backend } from '../api'
import { ElMessage, ElMessageBox } from 'element-plus'

const alerts = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const loading = ref(false)

// 商品 id -> 名称 映射（用于表格显示商品名）
const goodsNameMap = ref({})

// 筛选条件
const filterGoodsId = ref(null)
const filterType = ref(null)
const filterStatus = ref(null)

// 统计
const stats = ref(null)

// 加载商品名映射
async function loadGoodsNameMap() {
  try {
    const resp = await backend.get('/api/goods')
    const map = {}
    resp.data.forEach((g) => { map[g.id] = g.goodsName })
    goodsNameMap.value = map
  } catch (e) {
    // 失败不影响主流程
  }
}

const goodsName = (id) => goodsNameMap.value[id] || `商品${id}`

const statusTag = (s) => {
  const map = { 未处理: 'danger', 已处理: 'success', 已忽略: 'info' }
  return map[s] || 'info'
}
const typeTag = (t) => (t === '上涨' ? 'danger' : 'success')

const statCards = computed(() => {
  if (!stats.value) return []
  const byStatus = {}
  ;(stats.value.byStatus || []).forEach((s) => {
    byStatus[s.status] = s.cnt
  })
  const byType = {}
  ;(stats.value.byType || []).forEach((t) => {
    byType[t.type] = t.cnt
  })
  return [
    { label: '告警总数', value: (byStatus['未处理'] || 0) + (byStatus['已处理'] || 0) + (byStatus['已忽略'] || 0) },
    { label: '未处理', value: byStatus['未处理'] || 0, color: '#f56c6c' },
    { label: '上涨告警', value: byType['上涨'] || 0, color: '#e6a23c' },
    { label: '下跌告警', value: byType['下跌'] || 0, color: '#67c23a' },
  ]
})

async function loadStats() {
  try {
    const resp = await backend.get('/api/alert/stats')
    stats.value = resp.data
  } catch (e) {
    // 统计失败不阻断主流程
  }
}

async function loadAlerts() {
  loading.value = true
  try {
    const params = { page: page.value, pageSize: pageSize.value }
    if (filterGoodsId.value) params.goodsId = filterGoodsId.value
    if (filterType.value) params.alertType = filterType.value
    if (filterStatus.value) params.status = filterStatus.value

    const resp = await backend.get('/api/alert', { params })
    const data = resp.data
    alerts.value = data.list || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error('加载告警列表失败')
  } finally {
    loading.value = false
  }
}

async function markStatus(row, status) {
  try {
    await backend.put(`/api/alert/${row.id}/status`, { status })
    ElMessage.success(`已标记为「${status}」`)
    loadAlerts()
    loadStats()
  } catch (e) {
    ElMessage.error('操作失败')
  }
}

function onFilter() {
  page.value = 1
  loadAlerts()
}

function onPageChange(p) {
  page.value = p
  loadAlerts()
}

onMounted(() => {
  loadGoodsNameMap()
  loadStats()
  loadAlerts()
})
</script>

<template>
  <div class="page-shell">
    <div class="page-head">
      <div class="page-head-left">
        <h2 class="page-title">告警看板</h2>
        <span class="page-desc">5 日累计涨跌或单日异动超过自适应阈值时自动触发，可标记处理状态</span>
      </div>
    </div>

    <div class="stat-row">
      <div class="stat-card" v-for="card in statCards" :key="card.label">
        <div class="stat-label">{{ card.label }}</div>
        <div class="stat-value" :style="{ color: card.color || '#333' }">{{ card.value }}</div>
      </div>
    </div>

    <div class="table-card">
      <div class="header-row">
        <span class="card-title">告警记录</span>
        <div class="filters">
          <el-select v-model="filterType" placeholder="告警类型" clearable style="width: 120px">
            <el-option label="上涨" value="上涨" />
            <el-option label="下跌" value="下跌" />
          </el-select>
          <el-select v-model="filterStatus" placeholder="状态" clearable style="width: 120px">
            <el-option label="未处理" value="未处理" />
            <el-option label="已处理" value="已处理" />
            <el-option label="已忽略" value="已忽略" />
          </el-select>
          <el-button type="primary" @click="onFilter">筛选</el-button>
        </div>
      </div>

      <el-table :data="alerts" v-loading="loading" class="alert-table">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="商品" width="100">
          <template #default="{ row }">{{ goodsName(row.goodsId) }}</template>
        </el-table-column>
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag :type="typeTag(row.alertType)" effect="light">{{ row.alertType }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="变化率(%)" width="110">
          <template #default="{ row }">
            <span :style="{ color: row.changeRate >= 0 ? '#e24b4a' : '#1d9e75', fontWeight: 500 }">
              {{ Number(row.changeRate).toFixed(2) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="阈值(%)" width="100">
          <template #default="{ row }">{{ Number(row.threshold).toFixed(1) }}</template>
        </el-table-column>
        <el-table-column label="触发周期" width="110">
          <template #default="{ row }">
            <el-tag
              size="small"
              effect="plain"
              :type="row.alertLevel === '单日' ? 'warning' : 'info'"
            >{{ row.alertLevel || '5日' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.alertStatus)" effect="light">{{ row.alertStatus }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="alertDate" label="告警日期" width="120" />
        <el-table-column label="操作" min-width="180">
          <template #default="{ row }">
            <el-button size="small" @click="markStatus(row, '已处理')">处理</el-button>
            <el-button size="small" @click="markStatus(row, '已忽略')">忽略</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pager">
        <el-pagination
          background
          layout="total, prev, pager, next"
          :total="total"
          :page-size="pageSize"
          :current-page="page"
          @current-change="onPageChange"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.stat-row {
  display: flex;
  gap: 16px;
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
  margin-top: 6px;
}
.table-card {
  margin-top: 16px;
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 10px;
  padding: 20px;
}
.card-title {
  font-size: 15px;
  font-weight: 500;
  color: #333;
}
.header-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 16px;
}
.header-row > span {
  white-space: nowrap;
}
.filters {
  display: flex;
  gap: 10px;
  flex-shrink: 0;
}
.alert-table :deep(.el-table th) {
  background: #fafafa;
  color: #666;
  font-weight: 500;
}
.alert-table :deep(.el-table) {
  border: none;
}
.pager {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
