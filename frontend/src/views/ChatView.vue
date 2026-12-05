<script setup>
import { ref, nextTick, onMounted, computed } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { AGENT_BASE } from '../api'

const STORAGE_KEY = 'pf_sessions'

// 大模型回复常带 Markdown（加粗/列表/表格），渲染前先做 XSS 过滤
marked.setOptions({ breaks: true, gfm: true })
function renderMd(text) {
  if (!text) return ''
  return DOMPurify.sanitize(marked.parse(String(text)))
}

// 会话列表：{ id, title, messages: [{role, content}], createdAt }
const sessions = ref([])
const currentSessionId = ref(null)
const input = ref('')
const loading = ref(false)
const chatBox = ref(null)

const currentSession = computed(() => {
  return sessions.value.find((s) => s.id === currentSessionId.value) || null
})

// 从 localStorage 加载会话
function loadSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    sessions.value = raw ? JSON.parse(raw) : []
  } catch (e) {
    sessions.value = []
  }
  // 没有会话则新建一个
  if (sessions.value.length === 0) {
    createSession()
  } else {
    currentSessionId.value = sessions.value[0].id
  }
}

function persist() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(sessions.value))
}

function createSession() {
  const session = {
    id: 's-' + Date.now(),
    title: '新对话',
    messages: [],
    createdAt: Date.now(),
  }
  sessions.value.unshift(session)
  currentSessionId.value = session.id
  persist()
}

function switchSession(id) {
  currentSessionId.value = id
  scrollToBottom()
}

function deleteSession(id) {
  const idx = sessions.value.findIndex((s) => s.id === id)
  if (idx === -1) return
  sessions.value.splice(idx, 1)
  if (currentSessionId.value === id) {
    currentSessionId.value = sessions.value.length ? sessions.value[0].id : null
  }
  if (sessions.value.length === 0) {
    createSession()
  }
  persist()
}

function scrollToBottom() {
  nextTick(() => {
    if (chatBox.value) {
      chatBox.value.scrollTop = chatBox.value.scrollHeight
    }
  })
}

async function send(text) {
  const msg = (text || input.value).trim()
  if (!msg || loading.value || !currentSession.value) return

  // 用户消息上屏
  currentSession.value.messages.push({ role: 'user', content: msg })
  // 第一条消息作为会话标题
  if (currentSession.value.messages.length === 1) {
    currentSession.value.title = msg.length > 20 ? msg.slice(0, 20) + '…' : msg
  }
  input.value = ''
  persist()
  scrollToBottom()

  // 先占位一条空的 AI 消息，随后逐块填充（打字机效果）
  const list = currentSession.value.messages
  list.push({ role: 'assistant', content: '' })
  const replyMsg = list[list.length - 1]

  loading.value = true
  try {
    const resp = await fetch(`${AGENT_BASE}/chat/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: msg, session_id: currentSession.value.id }),
    })
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`)
    }

    const reader = resp.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    // 按 SSE 的「空行分隔」规则切分事件
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let sep
      while ((sep = buffer.indexOf('\n\n')) >= 0) {
        const rawEvent = buffer.slice(0, sep)
        buffer = buffer.slice(sep + 2)
        applyEvent(rawEvent, replyMsg)
      }
    }
  } catch (e) {
    replyMsg.content = replyMsg.content || '[连接失败] 请确认 Agent 对话服务(8002)已启动'
  } finally {
    loading.value = false
    if (!replyMsg.content) {
      replyMsg.content = '（无回复）'
    }
    persist()
    scrollToBottom()
  }
}

/** 解析单条 SSE 事件并追加到消息 */
function applyEvent(rawEvent, replyMsg) {
  let event = ''
  let data = ''
  for (const line of rawEvent.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) data += line.slice(5).trim()
  }
  if (!data) return

  let payload
  try {
    payload = JSON.parse(data)
  } catch (e) {
    return
  }

  if (event === 'chunk' && payload.text) {
    replyMsg.content += payload.text
    scrollToBottom()
  } else if (event === 'meta') {
    replyMsg.intent = payload.intent
  }
}

function handleKeydown(e) {
  // Enter 发送，Shift+Enter 换行
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    send()
  }
}

onMounted(() => {
  loadSessions()
})
</script>

<template>
  <div class="chat-layout">
    <!-- 左侧会话历史栏 -->
    <div class="history-panel">
      <div class="history-header">
        <el-button class="new-btn" @click="createSession">
          <el-icon><Plus /></el-icon>
          <span>新对话</span>
        </el-button>
      </div>
      <div class="history-list">
        <div
          v-for="s in sessions"
          :key="s.id"
          class="history-item"
          :class="{ active: s.id === currentSessionId }"
          @click="switchSession(s.id)"
        >
          <span class="history-title">{{ s.title }}</span>
          <el-icon class="del-btn" @click.stop="deleteSession(s.id)">
            <Delete />
          </el-icon>
        </div>
      </div>
    </div>

    <!-- 右侧对话区 -->
    <div class="chat-panel">
      <!-- 顶部标题栏 -->
      <div class="chat-header">
        <span class="chat-title">{{ currentSession?.title || '新对话' }}</span>
      </div>

      <!-- 消息区 -->
      <div ref="chatBox" class="chat-body">
        <div v-if="currentSession && currentSession.messages.length === 0" class="empty-state">
          <div class="empty-title">商品价格预测助手</div>
          <div class="empty-sub">可以问我价格、预测、分析、告警相关问题</div>
          <div class="suggestions">
            <div
              v-for="q in ['查猪肉最近30天价格', '预测豆粕未来7天走势', '小麦价格最近为什么涨了很多', '看看最近有没有价格告警']"
              :key="q"
              class="suggestion-item"
              @click="send(q)"
            >{{ q }}</div>
          </div>        </div>

        <template v-for="(m, i) in (currentSession?.messages || [])" :key="i">
          <div v-if="m.role === 'user'" class="msg-user">
            <div class="msg-user-inner">{{ m.content }}</div>
          </div>
          <div v-else class="msg-assistant">
            <div class="avatar">AI</div>
            <div v-if="!m.content" class="msg-assistant-text typing">
              正在思考<span class="dot">.</span><span class="dot">.</span><span class="dot">.</span>
            </div>
            <div v-else class="msg-assistant-text markdown" v-html="renderMd(m.content)"></div>
          </div>
        </template>
      </div>

      <!-- 底部输入区 -->
      <div class="chat-input-area">
        <div class="input-box">
          <textarea
            v-model="input"
            class="input-textarea"
            placeholder="输入你的问题，Enter 发送，Shift+Enter 换行"
            rows="1"
            @keydown="handleKeydown"
          ></textarea>
          <el-button
            class="send-btn"
            type="primary"
            :disabled="!input.trim() || loading"
            :loading="loading"
            @click="send()"
          >
            <el-icon v-if="!loading"><Promotion /></el-icon>
            <span v-if="!loading">发送</span>
          </el-button>
        </div>
        <div class="input-hint">内容由 AI 生成，请基于真实数据参考</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chat-layout {
  display: flex;
  height: 100vh;
}

/* 左侧历史栏 */
.history-panel {
  width: 260px;
  flex-shrink: 0;
  background: #f0f0f0;
  border-right: 1px solid #e5e5e5;
  display: flex;
  flex-direction: column;
}
.history-header {
  padding: 12px;
}
.new-btn {
  width: 100%;
  justify-content: flex-start;
  background: #fff;
  border: 1px solid #e5e5e5;
  border-radius: 8px;
}
.history-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 8px;
}
.history-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  color: #333;
  font-size: 13px;
  margin-bottom: 2px;
}
.history-item:hover {
  background: #e8e8e8;
}
.history-item.active {
  background: #e0e0e0;
  font-weight: 500;
}
.history-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.del-btn {
  color: #aaa;
  font-size: 14px;
  opacity: 0;
  transition: opacity 0.2s;
}
.history-item:hover .del-btn {
  opacity: 1;
}
.del-btn:hover {
  color: #e24b4a;
}

/* 右侧对话区 */
.chat-panel {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: #fff;
}
.chat-header {
  height: 56px;
  display: flex;
  align-items: center;
  padding: 0 24px;
  border-bottom: 1px solid #f0f0f0;
}
.chat-title {
  font-size: 15px;
  font-weight: 500;
  color: #333;
}

/* 消息区 */
.chat-body {
  flex: 1;
  overflow-y: auto;
  padding: 24px 0;
}
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 0 40px;
}
.empty-title {
  font-size: 24px;
  font-weight: 500;
  color: #333;
  margin-bottom: 8px;
}
.empty-sub {
  color: #999;
  font-size: 14px;
  margin-bottom: 32px;
}
.suggestions {
  width: 100%;
  max-width: 600px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.suggestion-item {
  padding: 14px 18px;
  border: 1px solid #e5e5e5;
  border-radius: 10px;
  color: #555;
  font-size: 14px;
  cursor: pointer;
  transition: all 0.2s;
  text-align: left;
}
.suggestion-item:hover {
  border-color: #4d8fef;
  color: #4d8fef;
  background: #f7f9fe;
}

.msg-user {
  display: flex;
  justify-content: flex-end;
  padding: 0 24px;
  margin-bottom: 20px;
}
.msg-user-inner {
  max-width: 70%;
  padding: 10px 16px;
  background: #f0f4ff;
  border-radius: 10px;
  color: #333;
  font-size: 14px;
  line-height: 1.6;
  white-space: pre-wrap;
}
.msg-assistant {
  display: flex;
  gap: 12px;
  padding: 0 24px;
  margin-bottom: 20px;
}
.avatar {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: #4d8fef;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 500;
  flex-shrink: 0;
}
.msg-assistant-text {
  max-width: 75%;
  color: #333;
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-wrap;
  padding-top: 4px;
}

/* ===== Markdown 渲染样式（v-html 内容不属于 scoped 作用域，用 :deep 穿透） ===== */
.msg-assistant-text.markdown {
  white-space: normal;
}
.msg-assistant-text.markdown :deep(p) {
  margin: 0 0 8px;
}
.msg-assistant-text.markdown :deep(p:last-child) {
  margin-bottom: 0;
}
.msg-assistant-text.markdown :deep(ul),
.msg-assistant-text.markdown :deep(ol) {
  margin: 6px 0 8px;
  padding-left: 20px;
}
.msg-assistant-text.markdown :deep(li) {
  margin: 3px 0;
}
.msg-assistant-text.markdown :deep(strong) {
  color: #1f2328;
  font-weight: 600;
}
.msg-assistant-text.markdown :deep(code) {
  background: #f4f5f7;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 13px;
  font-family: ui-monospace, Consolas, monospace;
  color: #c7254e;
}
.msg-assistant-text.markdown :deep(pre) {
  background: #f7f8fa;
  padding: 10px 12px;
  border-radius: 8px;
  overflow-x: auto;
  margin: 8px 0;
}
.msg-assistant-text.markdown :deep(pre code) {
  background: none;
  padding: 0;
  color: #333;
}
.msg-assistant-text.markdown :deep(table) {
  border-collapse: collapse;
  margin: 8px 0;
  font-size: 13px;
}
.msg-assistant-text.markdown :deep(th),
.msg-assistant-text.markdown :deep(td) {
  border: 1px solid #e5e5e5;
  padding: 6px 10px;
  text-align: left;
}
.msg-assistant-text.markdown :deep(th) {
  background: #f7f8fa;
  font-weight: 600;
}
.msg-assistant-text.markdown :deep(blockquote) {
  margin: 8px 0;
  padding: 4px 12px;
  border-left: 3px solid #d9d9d9;
  color: #666;
}
.msg-assistant-text.markdown :deep(h1),
.msg-assistant-text.markdown :deep(h2),
.msg-assistant-text.markdown :deep(h3) {
  font-size: 15px;
  margin: 10px 0 6px;
}
.typing {
  color: #999;
}
.dot {
  animation: blink 1.4s infinite;
}
.dot:nth-child(2) {
  animation-delay: 0.2s;
}
.dot:nth-child(3) {
  animation-delay: 0.4s;
}
@keyframes blink {
  0%, 80%, 100% { opacity: 0; }
  40% { opacity: 1; }
}

/* 输入区 */
.chat-input-area {
  padding: 16px 24px 12px;
}
.input-box {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  border: 1px solid #e5e5e5;
  border-radius: 12px;
  padding: 10px 12px;
  transition: border-color 0.2s;
}
.input-box:focus-within {
  border-color: #4d8fef;
}
.input-textarea {
  flex: 1;
  border: none;
  outline: none;
  resize: none;
  font-size: 14px;
  line-height: 1.6;
  font-family: inherit;
  max-height: 120px;
  background: transparent;
}
.send-btn {
  border-radius: 8px;
  flex-shrink: 0;
}
.input-hint {
  text-align: center;
  color: #bbb;
  font-size: 12px;
  margin-top: 8px;
}
</style>
