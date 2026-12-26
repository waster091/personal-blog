<!-- 后台文章列表页：显示草稿和已发布文章，并提供新建、编辑和查看入口。 -->
<script setup lang="ts">
import { formatPostDate } from '../formatPostDate'
import { onMounted, ref } from 'vue'
import { EditPen } from '@element-plus/icons-vue'
import { RouterLink } from 'vue-router'

// 定义后台列表接口返回的每条文章摘要。
type PostSummary = {
  id: number
  title: string
  updated_at: string | null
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
// 记录正在删除的草稿编号，防止请求期间重复点击。
const deletingPostId = ref<number | null>(null)
const deleteErrorMessage = ref('')

// 确认后调用删除接口，成功后从页面列表移除草稿。
async function deleteDraft(post: PostSummary) {
  if (deletingPostId.value !== null) return
  if (!window.confirm(`确定删除草稿「${post.title}」吗？`)) return

  deleteErrorMessage.value = ''
  deletingPostId.value = post.id

  try {
    const response = await fetch(`/api/admin/posts/${post.id}`, {
      method: 'DELETE',
    })

    if (response.status === 401) {
      deleteErrorMessage.value = '登录已失效，请重新登录后再删除。'
      return
    }

    if (!response.ok) {
      deleteErrorMessage.value =
        response.status === 404
          ? '找不到可删除的草稿，请刷新列表后确认文章状态。'
          : '删除失败，请稍后重试。'
      return
    }

    // 后端确认删除成功后，保留列表中其他文章。
    posts.value = posts.value.filter((item) => item.id !== post.id)
  } catch {
    deleteErrorMessage.value = '连接后端失败，请检查本地后端是否在运行。'
  } finally {
    deletingPostId.value = null
  }
}
// 记录正在下架的文章编号，以及下架失败时要显示的提示。
const unpublishingPostId = ref<number | null>(null)
const unpublishErrorMessage = ref('')

// 管理员确认后调用下架接口，成功后重新读取文章列表。
async function unpublishPost(post: PostSummary) {
  if (unpublishingPostId.value !== null) return

  if (!window.confirm(`确定下架「${post.title}」吗？下架后访客将无法查看。`)) {
    return
  }

  unpublishErrorMessage.value = ''
  unpublishingPostId.value = post.id

  try {
    const response = await fetch(`/api/admin/posts/${post.id}/unpublish`, {
      method: 'POST',
    })

    if (response.status === 401) {
      unpublishErrorMessage.value = '登录已失效，请重新登录后再下架。'
      return
    }

    if (!response.ok) {
      unpublishErrorMessage.value =
        response.status === 404
          ? '找不到可下架的文章，请刷新列表后确认文章状态。'
          : '下架失败，请稍后重试。'
      return
    }

    // 下架时可能把修改稿的标题带入草稿，重新读取列表可拿到最新标题和状态。
    await loadPosts()
  } catch {
    unpublishErrorMessage.value = '连接后端失败，请稍后重试。'
  } finally {
    unpublishingPostId.value = null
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
        <div>
          <RouterLink class="row-title" :to="`/admin/posts/${post.id}/edit`">{{ post.title }}</RouterLink>
          <small v-if="post.updated_at">最后修改 <time :datetime="post.updated_at">{{ formatPostDate(post.updated_at) }}</time></small>
        </div>
        <div class="row-actions">
          <RouterLink v-if="post.status === 'published'" :to="`/post/${post.id}`">查看文章</RouterLink>
          <RouterLink :to="`/admin/posts/${post.id}/edit`">
            {{ post.status === 'draft' ? '编辑草稿' : '编辑文章' }}
          </RouterLink>
          <!-- 只给草稿显示删除入口，提交期间禁用删除按钮。 -->
          <button v-if="post.status === 'draft'" type="button" :disabled="deletingPostId !== null"
            @click="deleteDraft(post)">
            {{ deletingPostId === post.id ? '删除中…' : '删除草稿' }}
          </button>
          <!-- 仅对已发布文章显示下架按钮，请求期间禁用下架操作。 -->
          <button v-if="post.status === 'published'" type="button" :disabled="unpublishingPostId !== null"
            @click="unpublishPost(post)">
            {{ unpublishingPostId === post.id ? '下架中…' : '下架' }}
          </button>
        </div>
      </li>
    </ul>
    <!-- 删除失败时，在列表下方显示原因。 -->
    <p v-if="deleteErrorMessage" class="notice" role="alert">{{ deleteErrorMessage }}</p>
    <!-- 下架失败时，在列表下方显示原因。 -->
    <p v-if="unpublishErrorMessage" class="notice" role="alert">{{ unpublishErrorMessage }}</p>
  </section>
</template>
