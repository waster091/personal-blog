<!-- AI 写作助手：主动请求建议，并把选中的标题、摘要或标签填入当前表单。 -->
<script setup lang="ts">
import { onUnmounted, ref } from 'vue'
import { useAdminSession } from '../composables/useAdminSession'
import { parsePostTags } from '../postTags'

type Suggestions = { title: string; summary: string; tags: string[] }
const title = defineModel<string>('title', { required: true })
const body = defineModel<string>('body', { required: true })
const tags = defineModel<string>('tags', { required: true })
const { currentUsername } = useAdminSession()
const suggestions = ref<Suggestions | null>(null)
const isLoading = ref(false)
const message = ref('')
const applied = ref({ title: false, summary: false, tags: false })
let request: AbortController | undefined

// 仅在点击生成时发送当前正文。请求期间正文变化时，提示重新生成。
async function generate() {
  if (isLoading.value || !currentUsername.value) return
  const draftText = body.value.trim()
  if (!draftText || Array.from(draftText).length > 30_000) {
    message.value = '请输入 1 到 30,000 个字符的正文。'
    return
  }

  request = new AbortController()
  isLoading.value = true
  suggestions.value = null
  message.value = ''
  applied.value = { title: false, summary: false, tags: false }

  try {
    const response = await fetch('/api/admin/writing-suggestions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ body: draftText }),
      signal: request.signal,
    })
    if (!response.ok) {
      const result: { detail?: unknown } = await response.json().catch(() => ({}))
      message.value = response.status === 401
        ? '登录已失效，请重新登录。'
        : typeof result.detail === 'string' ? result.detail : '生成建议失败，请稍后重试。'
      return
    }
    const result: Suggestions = await response.json()
    if (draftText !== body.value.trim()) {
      message.value = '正文已有改动，请根据最新内容重新生成。'
      return
    }
    suggestions.value = result
  } catch {
    if (!request.signal.aborted) message.value = '未能连接写作助手，请稍后重试。'
  } finally {
    request = undefined
    isLoading.value = false
  }
}

onUnmounted(() => request?.abort())

// 采纳只改动表单，摘要作为开头段落，标签与已有输入合并。
function applySuggestion(field: keyof Suggestions) {
  const result = suggestions.value
  if (!result || applied.value[field]) return
  if (field === 'title') title.value = result.title.slice(0, 200)
  if (field === 'summary') body.value = `${result.summary.trim()}\n\n${body.value}`
  if (field === 'tags') tags.value = parsePostTags([tags.value, ...result.tags].join(',')).join(', ')
  applied.value[field] = true
}
</script>

<template>
  <details v-if="currentUsername" class="writing-assistant">
    <summary>AI 写作助手</summary>
    <p>点击生成会将当前正文发送给 DeepSeek。</p>
    <button type="button" :disabled="isLoading || !body.trim()" @click="generate">
      {{ isLoading ? '生成中…' : '生成写作建议' }}
    </button>
    <p v-if="message" role="status">{{ message }}</p>
    <dl v-if="suggestions" class="suggestions">
      <dt>标题</dt>
      <dd>
        {{ suggestions.title }}
        <button type="button" :disabled="applied.title" @click="applySuggestion('title')">
          {{ applied.title ? '已采用' : '替换标题' }}
        </button>
      </dd>
      <dt>摘要</dt>
      <dd>
        {{ suggestions.summary }}
        <button type="button" :disabled="applied.summary" @click="applySuggestion('summary')">
          {{ applied.summary ? '已采用' : '插入正文开头' }}
        </button>
      </dd>
      <dt>标签</dt>
      <dd>
        {{ suggestions.tags.join('、') }}
        <button type="button" :disabled="applied.tags || !suggestions.tags.length" @click="applySuggestion('tags')">
          {{ applied.tags ? '已采用' : '添加标签' }}
        </button>
      </dd>
    </dl>
  </details>
</template>

<style scoped>
.writing-assistant {
  margin-top: 1rem;
}

.suggestions dt {
  font-weight: 600;
}

.suggestions dd {
  margin: 0.25rem 0 0.75rem;
}
</style>
