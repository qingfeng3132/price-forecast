<script setup>
import { useRoute } from 'vue-router'

const route = useRoute()

const menus = [
  { path: '/', title: '智能对话', icon: 'ChatDotRound' },
  { path: '/price', title: '价格趋势', icon: 'TrendCharts' },
  { path: '/forecast', title: '价格预测', icon: 'DataLine' },
  { path: '/compare', title: '多商品对比', icon: 'Histogram' },
  { path: '/intel', title: '市场情报', icon: 'Reading' },
  { path: '/alert', title: '告警看板', icon: 'Bell' },
]
</script>

<template>
  <el-container class="layout">
    <el-aside width="220px" class="aside">
      <div class="logo">
        <span class="logo-dot"></span>
        <span class="logo-text">价格预测系统</span>
      </div>
      <el-menu :default-active="route.path" router class="menu">
        <el-menu-item v-for="m in menus" :key="m.path" :index="m.path">
          <el-icon><component :is="m.icon" /></el-icon>
          <span>{{ m.title }}</span>
        </el-menu-item>
      </el-menu>

      <div class="aside-footer">
        <div class="aside-line"></div>
        <div class="aside-tip">数据每日 18:00 自动更新</div>
        <div class="aside-ver">v1.0 · 农产品期货</div>
      </div>
    </el-aside>

    <el-main class="main">
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.layout {
  height: 100vh;
  display: flex;
  width: 100%;
}
.aside {
  background: #1e1e1e;
  color: #e8e8e8;
  flex-shrink: 0;
  border-right: 1px solid #2a2a2a;
  display: flex;
  flex-direction: column;
}
.logo {
  height: 56px;
  line-height: 56px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 20px;
  border-bottom: 1px solid #2a2a2a;
}
.logo-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #4d8fef;
  display: inline-block;
}
.logo-text {
  font-size: 15px;
  font-weight: 500;
  color: #f0f0f0;
}
.menu {
  border-right: none;
  background: transparent;
  padding-top: 8px;
  flex: 1;
  overflow-y: auto;
}
.menu::-webkit-scrollbar {
  width: 4px;
}
.menu::-webkit-scrollbar-thumb {
  background: #333;
}
.aside-footer {
  padding: 12px 18px 16px;
}
.aside-line {
  height: 1px;
  background: #2a2a2a;
  margin-bottom: 10px;
}
.aside-tip {
  font-size: 11.5px;
  color: #6b6b6b;
  line-height: 1.7;
}
.aside-ver {
  font-size: 11px;
  color: #4a4a4a;
  margin-top: 2px;
}
.menu :deep(.el-menu-item) {
  color: #b0b0b0;
  height: 46px;
  line-height: 46px;
  margin: 2px 8px;
  border-radius: 6px;
}
.menu :deep(.el-menu-item:hover) {
  background: #2a2a2a;
  color: #e0e0e0;
}
.menu :deep(.el-menu-item.is-active) {
  color: #fff;
  background: #2f2f2f;
}
.main {
  flex: 1;
  min-width: 0;
  padding: 0;
  background: #f1f2f4;
  overflow: auto;
}
</style>
