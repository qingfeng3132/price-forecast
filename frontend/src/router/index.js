import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'chat',
      component: () => import('../views/ChatView.vue'),
      meta: { title: '智能对话' },
    },
    {
      path: '/price',
      name: 'price',
      component: () => import('../views/PriceView.vue'),
      meta: { title: '价格趋势' },
    },
    {
      path: '/forecast',
      name: 'forecast',
      component: () => import('../views/ForecastView.vue'),
      meta: { title: '价格预测' },
    },
    {
      path: '/compare',
      name: 'compare',
      component: () => import('../views/CompareView.vue'),
      meta: { title: '多商品对比' },
    },
    {
      path: '/intel',
      name: 'intel',
      component: () => import('../views/MarketIntelView.vue'),
      meta: { title: '市场情报' },
    },
    {
      path: '/alert',
      name: 'alert',
      component: () => import('../views/AlertView.vue'),
      meta: { title: '告警看板' },
    },
  ],
})

export default router
