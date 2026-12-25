<!-- 后台文章列表页：显示草稿和已发布文章，并提供新建、编辑和查看入口。 -->
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { EditPen } from '@element-plus/icons-vue'
import { RouterLink } from 'vue-router'

// 定义后台列表接口返回的每条文章摘要。
type PostSummary = {
  id: number
  title: string
  status: 'draft' | 'published'
}

// 保存文章列表、加载状态和错误提示。
const posts = ref<PostSummary[]>([])
const isLoading = ref(true)
const errorMessage = ref('')

// 进入页面时向 FastAPI 读取文章列表，并处理未登录的情况。
async function loadPosts() {
  try {
    const response = await fetch('/api/admin/posts')

    if (response.status === 401) {
      errorMessage.value = '请先登录管理员账号。'
      return
    }

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }

    posts.value = await response.json()
  } catch (error) {
    errorMessage.value = '文章列表加载失败，请检查后端终端。'
    console.error(error)
  } finally {
    isLoading.value = false
  }
}

onMounted(loadPosts)
</script>

<template>
  <section class="container workspace">
    <div class="workspace-bar">
      <h1>文章管理</h1>
      <RouterLink v-if="!isLoading && !errorMessage" class="write-link" to="/admin/posts/new">
        <EditPen aria-hidden="true" />新建草稿
      </RouterLink>
    </div>

    <!-- 仅在会话验证通过后显示文章。 -->
    <p v-if="isLoading" class="notice" role="status">正在加载文章…</p>
    <div v-else-if="errorMessage" class="notice">
      <p role="status">{{ errorMessage }}</p>
      <RouterLink class="write-link" to="/admin/login">管理员登录</RouterLink>
    </div>
    <p v-else-if="!posts.length" class="notice">还没有文章。</p>
    <ul v-else class="post-table paper">
      <li v-for="post in posts" :key="post.id">
        <span class="state" :class="{ published: post.status === 'published' }">
          {{ post.status === 'draft' ? '草稿' : '已发布' }}
        </span>
        <RouterLink class="row-title" :to="`/admin/posts/${post.id}/edit`">{{ post.title }}</RouterLink>
        <div class="row-actions">
          <RouterLink v-if="post.status === 'published'" :to="`/post/${post.id}`">查看文章</RouterLink>
          <RouterLink :to="`/admin/posts/${post.id}/edit`">
            {{ post.status === 'draft' ? '编辑草稿' : '编辑文章' }}
          </RouterLink>
        </div>
      </li>
    </ul>
  </section>
</template>
