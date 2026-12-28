<!-- 后台文章列表页：按标题和状态筛选文章，支持批量添加、发布、下架和删除。 -->
<script setup lang="ts">
import { adminFetch, confirmAction, notice } from '../interaction'
import { ElSkeleton } from 'element-plus/es/components/skeleton/index'
import { readMarkdown } from '../markdownImport'
import SchedulePanel from '../components/SchedulePanel.vue'
import BackupJobs from '../components/BackupJobs.vue'
import { send, refreshSite } from '../site'
import { downloadBackup } from '../downloadBackup'
import { formatPostDate } from '../formatPostDate'
import { computed, onMounted, ref, watch } from 'vue'
import { EditPen } from '@element-plus/icons-vue'
import { ElInput } from 'element-plus/es/components/input/index'
import { RouterLink, useRoute } from 'vue-router'

// 定义后台列表接口返回的每条文章摘要。
type PostSummary = {
  id: number
  due_at: string | null
  edit_version: number
  private: boolean
  pinned: boolean
  category_id: number | null
  title: string
  updated_at: string | null
  status: 'draft' | 'published'
  has_revision: boolean
  tags: string[]
}

type PostFilter = 'all' | PostSummary['status'] | 'revision' | 'private' | 'scheduled' | 'pinned'
type BatchPostAction = 'delete' | 'publish' | 'unpublish'

// 保存文章列表、加载状态和错误提示。
const posts = ref<PostSummary[]>([])
const isLoading = ref(true)
const errorMessage = ref('')

// 在已加载的列表里同时按标题和状态筛选。
const backup = Boolean(useRoute().meta.backup)
const titleQuery = ref('')
const tagFilter = ref('')
const tags = computed(() => [...new Set(posts.value.flatMap(post => post.tags))].sort())
const statusFilter = ref<PostFilter>('all')
const visiblePosts = computed(() => {
  const title = titleQuery.value.trim().toLowerCase()
  return posts.value.filter(post => {
    const matchesStatus = {
      all: true, private: post.private, scheduled: Boolean(post.due_at), pinned: post.pinned,
      revision: post.has_revision, published: post.status === 'published', draft: post.status === 'draft',
    }[statusFilter.value]
    return matchesStatus && (!tagFilter.value || post.tags.includes(tagFilter.value)) && post.title.toLowerCase().includes(title)
  })
})

// 草稿可以发布或删除，已发布文章可以下架。切换筛选时取消原来的勾选。
const selectedPostIds = ref<number[]>([])
const selectedPosts = computed(() => {
  const ids = new Set(selectedPostIds.value)
  return visiblePosts.value.filter(post => ids.has(post.id))
})
const selectedDraftIds = computed(() =>
  selectedPosts.value.filter(post => post.status === 'draft').map(post => post.id),
)
const selectedPublishedIds = computed(() =>
  selectedPosts.value.filter(post => post.status === 'published').map(post => post.id),
)

watch([titleQuery, statusFilter, tagFilter], () => {
  selectedPostIds.value = []
})

// 进入页面时向 FastAPI 读取文章列表，并处理未登录的情况。
async function loadPosts() {
  errorMessage.value = ''
  try {
    const response = await adminFetch('/api/admin/posts')

    if (response.status === 401) {
      errorMessage.value = '请先登录管理员账号。'
      return
    }

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }

    posts.value = await response.json()
    const availableIds = new Set(visiblePosts.value.map(post => post.id))
    selectedPostIds.value = selectedPostIds.value.filter(id => availableIds.has(id))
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
  if (!await confirmAction(`确定把草稿「${post.title}」移入回收站吗？`)) return

  deleteErrorMessage.value = ''
  deletingPostId.value = post.id

  try {
    const response = await adminFetch(`/api/admin/posts/${post.id}`, {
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

    // 后端确认移入回收站后，从正常列表移除草稿。
    posts.value = posts.value.filter((item) => item.id !== post.id)
    selectedPostIds.value = selectedPostIds.value.filter(id => id !== post.id)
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

  if (!await confirmAction(`确定下架「${post.title}」吗？下架后访客将无法查看。`)) {
    return
  }

  unpublishErrorMessage.value = ''
  unpublishingPostId.value = post.id

  try {
    const response = await adminFetch(`/api/admin/posts/${post.id}/unpublish`, {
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
    selectedPostIds.value = selectedPostIds.value.filter(id => id !== post.id)
    void refreshSite()
    await loadPosts()
  } catch {
    unpublishErrorMessage.value = '连接后端失败，请稍后重试。'
  } finally {
    unpublishingPostId.value = null
  }
}
// 记录批量操作状态，避免重复提交或同时发起另一次修改。
const batchTitles = ref('')
const batchAction = ref<'create' | 'manage' | BatchPostAction | null>(null)
const batchMessage = ref('')
const isChangingPosts = computed(() =>
  batchAction.value !== null || deletingPostId.value !== null || unpublishingPostId.value !== null,
)

// 批量添加时，每行文字创建一篇空白草稿。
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
    const response = await adminFetch('/api/admin/posts/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ drafts: titles.map(title => ({ title })) }),
    })
    if (!response.ok) {
      batchMessage.value = response.status === 401 ? '登录已失效，请重新登录。' : '批量添加失败。'
      return
    }

    const result: { items: { id: number }[] } = await response.json()
    batchTitles.value = ''
    tagFilter.value = ''
    titleQuery.value = ''
    statusFilter.value = 'all'
    batchMessage.value = `已添加 ${result.items.length} 篇草稿。`
    await loadPosts()
  } catch {
    batchMessage.value = '未能确认添加结果，请刷新列表后检查草稿是否已创建。'
  } finally {
    batchAction.value = null
  }
}

// 同一套提交流程处理批量发布、下架和删除，每次只提交符合条件的选中项。
const batchActionDetails = {
  delete: { label: '删除', item: '草稿', consequence: '可以在回收站恢复。' },
  publish: { label: '发布', item: '草稿', consequence: '私密草稿发布后仍然仅管理员可见，已有预约将取消。' },
  unpublish: { label: '下架', item: '已发布文章', consequence: '下架后文章将回到草稿并取消预约。' },
}

async function applyBatchAction(action: BatchPostAction) {
  const ids = action === 'unpublish' ? selectedPublishedIds.value : selectedDraftIds.value
  if (isChangingPosts.value || ids.length === 0) return

  const { label, item, consequence } = batchActionDetails[action]
  if (ids.length > 100) {
    batchMessage.value = `一次最多${label} 100 篇文章。`
    return
  }
  if (!await confirmAction(`确定${label}选中的 ${ids.length} 篇${item}吗？${consequence}`)) return

  batchAction.value = action
  batchMessage.value = ''
  try {
    const response = await adminFetch(`/api/admin/posts/batch-${action}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids }),
    })
    if (response.status === 409) {
      batchMessage.value = `部分文章状态已变化，整批未${label}。请核对列表后重新选择。`
      selectedPostIds.value = []
      await loadPosts()
      return
    }
    if (!response.ok) {
      batchMessage.value = response.status === 401 ? '登录已失效，请重新登录。' : `批量${label}失败。`
      return
    }

    const result: { ids: number[] } = await response.json()
    const changedIds = new Set(result.ids)
    selectedPostIds.value = selectedPostIds.value.filter(id => !changedIds.has(id))

    // 删除后直接移除对应行，发布或下架后重新读取最新的标题和状态。
    if (action === 'delete') {
      posts.value = posts.value.filter(post => !changedIds.has(post.id))
    } else {
      void refreshSite()
      await loadPosts()
    }
    batchMessage.value = `已${label} ${result.ids.length} 篇${item}。`
  } catch {
    batchMessage.value = `未能确认${label}结果，请刷新列表后确认。`
  } finally {
    batchAction.value = null
  }
}

// 支持下载单篇 ZIP 或全站文章备份，等待期间防止重复发起导出。
const exporting = ref(false)
const exportMessage = ref('')

async function exportPosts(postId?: number | number[]) {
  if (exporting.value) return
  exporting.value = true
  exportMessage.value = '正在打包文章和配图…'
  try {
    await downloadBackup(postId)
    exportMessage.value = '备份已生成，请查看浏览器下载。'
  } catch (error) {
    exportMessage.value = error instanceof Error ? error.message : '下载备份失败。'
  } finally {
    exporting.value = false
  }
}

const scheduled = ref<PostSummary>()
const importer = ref<HTMLInputElement>()
const localImages = ref<string[]>([])
const publicIds = computed(() => selectedPosts.value
  .filter(post => post.status === 'published' && !post.private).map(post => post.id))

// 同一入口处理单篇和批量管理，提交后从数据库重新读取实际状态。
async function manage(path: string, data: object, method: 'POST' | 'PUT') {
  if (isChangingPosts.value) return
  batchAction.value = 'manage'
  try {
    await send(path, data, method)
    notice.success('文章状态已更新')
    selectedPostIds.value = []
    void refreshSite()
  } catch (e) {
    notice.error(String(e))
  } finally {
    await loadPosts()
    batchAction.value = null
  }
}
function pin(ids: number[], pinned: boolean) {
  if (ids.length > 100) return notice.warning('一次最多处理 100 篇公开文章')
  return manage('admin/pin', { ids, pinned }, 'POST')
}
async function visibility(post: PostSummary) {
  const question = post.private
    ? '确定解除私密？已发布的文章会立即对访客公开。'
    : '确定转为私密？访客将立即失去访问权限，并取消这篇文章的预约和置顶。'
  if (await confirmAction(question)) {
    await manage(`admin/posts/${post.id}/visibility`,
      { private: !post.private, expected_version: post.edit_version }, 'PUT')
  }
}
function scheduleChanged() {
  scheduled.value = undefined
  void loadPosts()
}
function openSchedule(post: PostSummary) {
  scheduled.value = post
  window.scrollTo({ top: 0 })
}

// 全部文件解析成功后一次提交，沿用后端批量草稿的事务。
async function importFiles() {
  const input = importer.value
  if (!input?.files?.length || isChangingPosts.value) return
  const files = Array.from(input.files)
  input.value = ''
  if (files.length > 50) return notice.warning('每次最多导入 50 个文件')
  batchAction.value = 'create'
  localImages.value = []
  batchMessage.value = ''
  try {
    const items = await Promise.all(files.map(readMarkdown))
    await send('admin/posts/batch', { drafts: items.map(item => item.draft) }, 'POST')
    localImages.value = items.flatMap(item => item.local)
    statusFilter.value = 'draft'
    titleQuery.value = tagFilter.value = ''
    batchMessage.value = `已导入 ${items.length} 篇草稿。`
    notice.success(batchMessage.value)
    await loadPosts()
  } catch (e) {
    notice.error(String(e))
  } finally {
    batchAction.value = null
  }
}
onMounted(loadPosts)
</script>

<template>
  <section class="container workspace">
    <div class="workspace-bar">
      <h1>{{ backup ? '数据备份' : '文章管理' }}</h1>
      <button v-if="!isLoading && !errorMessage" type="button" :disabled="exporting" @click="exportPosts()">
        下载全站备份
      </button>
      <RouterLink v-if="!backup && !isLoading && !errorMessage" class="write-link" to="/admin/posts/new">
        <EditPen aria-hidden="true" />新建草稿
      </RouterLink>
    </div>

    <BackupJobs v-if="backup" />
    <SchedulePanel v-if="scheduled" :key="scheduled.id" :post-id="scheduled.id" :version="scheduled.edit_version"
      @close="scheduled = undefined" @changed="scheduleChanged" />
    <details v-if="localImages.length" open>
      <summary>以下本地图片需要重新上传并替换正文链接</summary>
      <p v-for="item in localImages" :key="item">{{ item }}</p>
    </details>
    <!-- 搜索和状态筛选都针对当前后台文章列表。 -->
    <div v-if="!isLoading && !errorMessage">
      <div class="editor-actions admin-post-controls">
        <ElInput v-model="titleQuery" class="search-field" clearable
          aria-label="搜索文章标题" placeholder="搜索文章标题…" :disabled="isChangingPosts" />
        <select v-model="tagFilter" class="admin-status-filter" aria-label="按标签筛选" :disabled="isChangingPosts">
          <option value="">全部标签</option>
          <option v-for="tag in tags" :key="tag">{{ tag }}</option>
        </select>
        <select v-model="statusFilter" class="admin-status-filter" aria-label="按文章状态筛选"
          :disabled="isChangingPosts">
          <option value="all">全部文章</option>
          <option value="draft">草稿</option>
          <option value="published">已发布</option>
          <option value="private">私密文章</option>
          <option value="scheduled">已预约</option>
          <option value="pinned">已置顶</option>
          <option value="revision">有待发布修改</option>
        </select>
      </div>

      <!-- 始终展示批量操作入口，并用数量标明各按钮会处理哪些选中项。 -->
      <div class="editor-actions admin-post-controls" role="group" aria-label="文章工具">
        <button type="button" :disabled="!visiblePosts.length || isChangingPosts"
          @click="selectedPostIds = selectedPosts.length === visiblePosts.length ? [] : visiblePosts.map(p => p.id)">
          {{ selectedPosts.length && selectedPosts.length === visiblePosts.length ? '取消全选' : '全选筛选结果' }}
        </button>
        <button type="button" :disabled="!selectedPosts.length || exporting || selectedPosts.length > 100"
          @click="exportPosts(selectedPostIds)">导出选中</button>
        <span v-if="selectedPosts.length > 100">单次最多导出 100 篇</span>
        <template v-if="!backup">
          <RouterLink class="text-link" to="/admin/trash">草稿回收站</RouterLink>
          <input ref="importer" hidden multiple type="file" accept=".md" @change="importFiles" />
          <button :disabled="isChangingPosts" @click="importer?.click()">导入 Markdown</button>
          <button :disabled="isChangingPosts || !publicIds.length" @click="pin(publicIds, true)">批量置顶（{{ publicIds.length }}）</button>
          <button :disabled="isChangingPosts || !publicIds.length" @click="pin(publicIds, false)">批量取消置顶</button>
          <details>
            <summary>批量添加</summary>
            <form @submit.prevent="createDrafts">
              <label for="batch-titles">每行输入一个草稿标题</label>
              <textarea id="batch-titles" v-model="batchTitles" rows="4" :disabled="isChangingPosts"></textarea>
              <button type="submit" :disabled="isChangingPosts">添加草稿</button>
            </form>
          </details>
          <button type="button" :disabled="isChangingPosts || !selectedDraftIds.length"
            @click="applyBatchAction('publish')">
            批量发布（{{ selectedDraftIds.length }}）
          </button>
          <button type="button" :disabled="isChangingPosts || !selectedPublishedIds.length"
            @click="applyBatchAction('unpublish')">
            批量下架（{{ selectedPublishedIds.length }}）
          </button>
          <button type="button" :disabled="isChangingPosts || !selectedDraftIds.length"
            @click="applyBatchAction('delete')">
            批量删除（{{ selectedDraftIds.length }}）
          </button>
        </template>
        <span aria-live="polite">已选 {{ selectedPosts.length }} 篇</span>
      </div>
    </div>
    <p v-if="exportMessage" class="notice" role="status">{{ exportMessage }}</p>
    <p v-if="batchMessage" class="notice" role="status">{{ batchMessage }}</p>

    <!-- 仅在会话验证通过后显示文章。 -->
    <ElSkeleton v-if="isLoading" animated :rows="8" />
    <div v-else-if="errorMessage" class="notice">
      <p role="status">{{ errorMessage }} <button @click="loadPosts">重试</button></p>
      <RouterLink class="write-link" to="/admin/login">管理员登录</RouterLink>
    </div>
    <p v-else-if="!visiblePosts.length" class="notice">
      {{ posts.length ? '没有符合条件的文章。' : '还没有文章。' }}
    </p>
    <ul v-else class="post-table paper">
      <li v-for="post in visiblePosts" :key="post.id">
        <div>
          <input v-model="selectedPostIds" type="checkbox" :value="post.id"
            :aria-label="`选择${post.status === 'draft' ? '草稿' : '文章'} ${post.title}`"
            :disabled="isChangingPosts" />
          <span class="state" :class="{ published: post.status === 'published' }">
            {{ post.status === 'draft' ? '草稿' : '已发布' }}
          </span>
        </div>
        <div>
          <RouterLink class="row-title" :to="`/admin/posts/${post.id}/edit`">{{ post.title }}</RouterLink>
          <span v-if="post.status === 'published' && post.has_revision" class="state">待发布修改</span>
          <span v-if="post.private" class="state">私密</span>
          <span v-if="post.pinned" class="state">置顶</span>
          <small v-if="post.due_at">预约 {{ new Date(post.due_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}) }}（北京）</small>
          <small v-if="post.tags.length"> {{ post.tags.join(' · ') }} </small>
          <small v-if="post.updated_at">最后修改 <time :datetime="post.updated_at">{{ formatPostDate(post.updated_at) }}</time></small>
        </div>
        <div class="row-actions">
          <button type="button" :disabled="exporting" @click="exportPosts(post.id)">导出</button>
          <template v-if="!backup">
            <RouterLink v-if="post.status === 'published'" :to="(post.private ? '/admin/read/' : '/post/') + post.id">查看文章</RouterLink>
            <button v-if="!post.private && post.status === 'published'" :disabled="isChangingPosts"
              @click="pin([post.id], !post.pinned)">{{ post.pinned ? '取消置顶' : '置顶' }}</button>
            <button :disabled="isChangingPosts" @click="visibility(post)">{{ post.private ? '解除私密' : '转为私密' }}</button>
            <button v-if="!post.private" :disabled="isChangingPosts" @click="openSchedule(post)">
              {{ post.due_at ? '管理预约' : '定时发布' }}
            </button>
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
          </template>
        </div>
      </li>
    </ul>
    <!-- 删除失败时，在列表下方显示原因。 -->
    <p v-if="deleteErrorMessage" class="notice" role="alert">{{ deleteErrorMessage }}</p>
    <!-- 下架失败时，在列表下方显示原因。 -->
    <p v-if="unpublishErrorMessage" class="notice" role="alert">{{ unpublishErrorMessage }}</p>
  </section>
</template>

<style scoped>
.row-actions { flex-wrap: wrap; max-width: 26rem; justify-content: end }
/* 筛选和批量按钮靠左排列，空间不足时换到下一行。 */
.admin-post-controls {
  flex-wrap: wrap;
  justify-content: flex-start;
}

.admin-status-filter {
  min-height: 38px;
  padding-inline: 12px;
  border: 1px solid var(--border);
  border-radius: var(--el-border-radius-base);
  background: var(--surface);
  color: inherit;
  font: inherit;
}
</style>
