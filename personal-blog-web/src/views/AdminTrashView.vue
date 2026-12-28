<!-- 草稿回收站：列出已删除的草稿，并按原编号恢复。 -->
<script setup lang="ts">
import { adminFetch } from '../interaction'
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { formatPostDate } from '../formatPostDate'

type TrashedPost = { id: number; title: string; deleted_at: string }
const posts = ref<TrashedPost[]>([])
const isLoading = ref(true)
const loadingError = ref('')
const message = ref('')
const restoringId = ref<number | null>(null)

// 使用管理员会话加载已删除的草稿。
async function loadTrash() {
  isLoading.value = true
  loadingError.value = ''
  try {
    const response = await adminFetch('/api/admin/trash')
    if (!response.ok) {
      loadingError.value = response.status === 401 ? '请先登录管理员账号。' : '回收站加载失败。'
      return
    }
    posts.value = await response.json()
  } catch {
    loadingError.value = '回收站加载失败，请检查网络后刷新。'
  } finally {
    isLoading.value = false
  }
}

// 数据库确认恢复后，从回收站移除这条记录。
async function restoreDraft(post: TrashedPost) {
  if (restoringId.value !== null) return
  restoringId.value = post.id
  message.value = ''
  try {
    const response = await adminFetch(`/api/admin/trash/${post.id}/restore`, { method: 'POST' })
    if (response.status === 401) {
      message.value = '登录已失效，请重新登录。'
      return
    }
    if (response.status === 404) {
      message.value = '这篇草稿已不在回收站，请查看文章管理。'
      posts.value = posts.value.filter(item => item.id !== post.id)
      return
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`)

    posts.value = posts.value.filter(item => item.id !== post.id)
    message.value = `已恢复「${post.title}」，可在文章管理中继续编辑。`
  } catch {
    message.value = '未能确认恢复结果，请刷新回收站后检查。'
  } finally {
    restoringId.value = null
  }
}

onMounted(loadTrash)
</script>

<template>
  <section class="container workspace">
    <div class="workspace-bar">
      <h1>草稿回收站</h1>
      <RouterLink class="text-link" to="/admin/posts">返回文章管理</RouterLink>
    </div>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="isLoading" class="notice" role="status">正在加载回收站…</p>
    <div v-else-if="loadingError" class="notice">
      <p role="alert">{{ loadingError }} <button @click="loadTrash">重试</button></p>
      <RouterLink class="text-link" to="/admin/login">管理员登录</RouterLink>
    </div>
    <p v-else-if="!posts.length" class="notice">回收站里没有草稿。</p>
    <ul v-else class="post-table paper">
      <li v-for="post in posts" :key="post.id">
        <span>已删除</span>
        <div>
          <strong>{{ post.title }}</strong>
          <small>删除于 <time :datetime="post.deleted_at">{{ formatPostDate(post.deleted_at) }}</time></small>
        </div>
        <div class="row-actions">
          <button type="button" :disabled="restoringId !== null" @click="restoreDraft(post)">
            {{ restoringId === post.id ? '恢复中…' : '恢复草稿' }}
          </button>
        </div>
      </li>
    </ul>
  </section>
</template>
