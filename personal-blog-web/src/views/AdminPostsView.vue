<!-- 后台文章列表页：管理草稿与已发布文章，支持批量添加和删除草稿。 -->
<script setup lang="ts">
import { formatPostDate } from '../formatPostDate'
import { computed, onMounted, ref } from 'vue'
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
  errorMessage.value = ''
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
    const availableIds = new Set(posts.value.filter(post => post.status === 'draft').map(post => post.id))
    selectedDraftIds.value = selectedDraftIds.value.filter(id => availableIds.has(id))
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
  if (isChangingPosts.value) return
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
    selectedDraftIds.value = selectedDraftIds.value.filter(id => id !== post.id)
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
  if (isChangingPosts.value) return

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
// 批量添加按每行一个标题创建空白草稿，勾选只适用于草稿。
const batchTitles = ref('')
const selectedDraftIds = ref<number[]>([])
const batchAction = ref<'create' | 'delete' | null>(null)
const batchMessage = ref('')
const isChangingPosts = computed(() =>
  batchAction.value !== null || deletingPostId.value !== null || unpublishingPostId.value !== null,
)

async function createDrafts() {
  if (isChangingPosts.value) return
  const titles = batchTitles.value.split(/\r?\n/).map(title => title.trim()).filter(Boolean)
  if (titles.length < 1 || titles.length > 50 || titles.some(title => title.length > 200)) {
    batchMessage.value = '请输入 1 到 50 个标题，每行一个，每个最多 200 个字符。'
    return
  }

  batchAction.value = 'create'
  batchMessage.value = ''
  try {
    const response = await fetch('/api/admin/posts/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ drafts: titles.map(title => ({ title })) }),
    })
    if (!response.ok) {
      batchMessage.value = response.status === 401 ? '登录已失效，请重新登录。' : '批量添加失败。'
      return
    }

    const result: { items: PostSummary[] } = await response.json()
    batchTitles.value = ''
    batchMessage.value = `已添加 ${result.items.length} 篇草稿。`
    await loadPosts()
  } catch {
    batchMessage.value = '未能确认添加结果，请刷新列表后检查草稿是否已创建。'
  } finally {
    batchAction.value = null
  }
}

async function deleteSelectedDrafts() {
  const ids = [...selectedDraftIds.value]
  if (isChangingPosts.value || ids.length === 0) return
  if (ids.length > 100) {
    batchMessage.value = '一次最多删除 100 篇草稿。'
    return
  }
  if (!window.confirm(`确定删除选中的 ${ids.length} 篇草稿吗？`)) return

  batchAction.value = 'delete'
  batchMessage.value = ''
  try {
    const response = await fetch('/api/admin/posts/batch-delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids }),
    })
    if (response.status === 409) {
      batchMessage.value = '部分草稿状态已变化，整批未删除。请重新核对列表。'
      await loadPosts()
      return
    }
    if (!response.ok) {
      batchMessage.value = response.status === 401 ? '登录已失效，请重新登录。' : '批量删除失败。'
      return
    }

    const result: { ids: number[] } = await response.json()
    const deletedIds = new Set(result.ids)
    posts.value = posts.value.filter(post => !deletedIds.has(post.id))
    selectedDraftIds.value = []
    batchMessage.value = `已删除 ${result.ids.length} 篇草稿。`
  } catch {
    batchMessage.value = '未能确认删除结果，请刷新列表后确认。'
  } finally {
    batchAction.value = null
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

    <!-- 管理员可以批量创建空白草稿，或删除已经勾选的草稿。 -->
    <div v-if="!isLoading && !errorMessage" class="editor-actions">
      <details>
        <summary>批量添加</summary>
        <form @submit.prevent="createDrafts">
          <label for="batch-titles">每行输入一个草稿标题</label>
          <textarea id="batch-titles" v-model="batchTitles" rows="4" :disabled="isChangingPosts"></textarea>
          <button type="submit" :disabled="isChangingPosts">添加草稿</button>
        </form>
      </details>
      <button v-if="selectedDraftIds.length" type="button" :disabled="isChangingPosts"
        @click="deleteSelectedDrafts">
        批量删除（{{ selectedDraftIds.length }}）
      </button>
    </div>
    <p v-if="batchMessage" class="notice" role="status">{{ batchMessage }}</p>

    <!-- 仅在会话验证通过后显示文章。 -->
    <p v-if="isLoading" class="notice" role="status">正在加载文章…</p>
    <div v-else-if="errorMessage" class="notice">
      <p role="status">{{ errorMessage }}</p>
      <RouterLink class="write-link" to="/admin/login">管理员登录</RouterLink>
    </div>
    <p v-else-if="!posts.length" class="notice">还没有文章。</p>
    <ul v-else class="post-table paper">
      <li v-for="post in posts" :key="post.id">
        <div>
          <input v-if="post.status === 'draft'" v-model="selectedDraftIds" type="checkbox"
            :value="post.id" :aria-label="`选择草稿 ${post.title}`" :disabled="isChangingPosts" />
          <span class="state" :class="{ published: post.status === 'published' }">
            {{ post.status === 'draft' ? '草稿' : '已发布' }}
          </span>
        </div>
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
          <button v-if="post.status === 'draft'" type="button" :disabled="isChangingPosts"
            @click="deleteDraft(post)">
            {{ deletingPostId === post.id ? '删除中…' : '删除草稿' }}
          </button>
          <!-- 仅对已发布文章显示下架按钮，请求期间禁用下架操作。 -->
          <button v-if="post.status === 'published'" type="button" :disabled="isChangingPosts"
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
