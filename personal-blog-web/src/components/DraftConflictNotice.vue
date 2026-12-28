<!-- 保存冲突提示：查看服务器版本，确认后可以在它的基础上继续使用当前输入。 -->
<script setup lang="ts">
import { adminFetch } from '../interaction'
import { ref } from 'vue'
import type { EditableDraft } from '../draftEditing'

const props = defineProps<{ postId: number }>()
const emit = defineEmits<{ reviewed: [latest: EditableDraft] }>()
const latest = ref<EditableDraft | null>(null)
const loading = ref(false)
const message = ref('')

// 每次核对都重新请求，使用刚刚显示给管理员的版本。
async function loadLatest() {
  if (loading.value) return
  loading.value = true
  latest.value = null
  message.value = ''
  try {
    const response = await adminFetch(`/api/admin/posts/${props.postId}`, { cache: 'no-store' })
    if (!response.ok) {
      message.value = response.status === 401 ? '请重新登录后再核对。' : '无法读取最新版，请到文章管理确认状态。'
      return
    }
    latest.value = await response.json()
  } catch {
    message.value = '读取最新版失败，请检查网络后重试。'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="notice" aria-label="保存冲突">
    <p role="alert">服务器已有更新，当前输入已保留。请核对最新版，再把需要保留的内容合并到编辑器。</p>
    <button type="button" :disabled="loading" @click="loadLatest">
      {{ loading ? '读取中…' : '查看服务器最新版' }}
    </button>
    <p v-if="message" role="status">{{ message }}</p>
    <div v-if="latest">
      <p><strong>{{ latest.title }}</strong></p>
      <p>摘要 {{ latest.summary || '自动生成' }}</p>
      <img v-if="latest.cover" :src="latest.cover.replace('/api/images/', '/api/admin/images/')" width="160" alt="服务器版封面" />
      <p v-if="latest.tags.length">标签 {{ latest.tags.join('、') }}</p>
      <textarea readonly aria-label="服务器版正文" :value="latest.body" rows="8"></textarea>
      <button type="button" @click="emit('reviewed', latest)">已核对，保留当前输入并继续编辑</button>
    </div>
  </section>
</template>
