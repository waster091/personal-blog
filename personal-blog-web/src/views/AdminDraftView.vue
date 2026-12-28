<!-- 新建草稿页：首次保存创建草稿，之后在原页继续编辑、保存和发布。 -->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { onBeforeRouteUpdate, RouterLink, useRoute, useRouter } from 'vue-router'
import { ElButton } from 'element-plus/es/components/button/index'
import PostEditor from '../components/PostEditor.vue'
import DraftRecoveryPrompt from '../components/DraftRecoveryPrompt.vue'
import DraftConflictNotice from '../components/DraftConflictNotice.vue'
import { isEditConflict, type EditableDraft } from '../draftEditing'
import { parsePostTags } from '../postTags'
import { useAdminSession } from '../composables/useAdminSession'
import { useLocalDraftRecovery } from '../composables/useLocalDraftRecovery'
import { useUnsavedChangesWarning } from '../composables/useUnsavedChangesWarning'

type SavedPost = Omit<EditableDraft, 'has_revision'>

const route = useRoute()
const router = useRouter()
const { currentUsername, checkSession } = useAdminSession()

// 表单和最近一次从服务器确认的内容分开存放。
const emptyText = { title: '', body: '', tags: '' }
const form = ref({ ...emptyText })
const savedText = ref({ ...emptyText })
const savedPostId = ref<number | null>(null)
const editVersion = ref<number>()
const firstSaveRequestId = ref<string>()
const hasConflict = ref(false)
const isPublished = ref(false)
const isLoading = ref(false)
const isSaving = ref(false)
const isPublishing = ref(false)
const isUploading = ref(false)
const loadError = ref('')
const message = ref('')
const hasUnsavedChanges = computed(() =>
  form.value.title !== savedText.value.title ||
  form.value.body !== savedText.value.body ||
  form.value.tags !== savedText.value.tags,
)

useUnsavedChangesWarning(hasUnsavedChanges)

// 首次保存前用新建页的键，拿到编号后按文章编号保留未保存的副本。
const recoveryKey = computed(() => !isLoading.value && !loadError.value && currentUsername.value
  ? `blog-draft:${currentUsername.value}:${savedPostId.value ?? 'new'}`
  : null,
)
const { pending, unavailable, restore, clear } = useLocalDraftRecovery(
  recoveryKey,
  computed(() => ({ ...form.value, editVersion: editVersion.value, requestId: firstSaveRequestId.value, requiresReview: hasConflict.value })),
  hasUnsavedChanges,
  ({ title, body, tags, editVersion: recoveredVersion, requestId, requiresReview }) => {
    form.value = { title, body, tags }
    if (recoveredVersion !== undefined) editVersion.value = recoveredVersion
    if (savedPostId.value === null) firstSaveRequestId.value = requestId
    hasConflict.value = Boolean(requiresReview)
  },
)

function useSavedPost(post: SavedPost) {
  savedPostId.value = post.id
  editVersion.value = post.edit_version
  isPublished.value = post.status === 'published'
  savedText.value = { title: post.title, body: post.body, tags: post.tags.join(', ') }
  form.value = { ...savedText.value }
}

// 网址保留草稿编号，刷新后仍打开同一篇；点击导航的「写文章」会打开空白表单。
onBeforeRouteUpdate(to => {
  if (to.query.draft === route.query.draft || to.query.draft === String(savedPostId.value)) return
  if (isSaving.value || isPublishing.value || isUploading.value) return false
  return !hasUnsavedChanges.value || window.confirm('还有未保存的修改，确定打开另一篇草稿吗？')
})

watch(() => route.query.draft, async (draftId, _previousId, onCleanup) => {
  if (typeof draftId === 'string' && draftId === String(savedPostId.value)) return
  loadError.value = ''
  message.value = ''
  savedPostId.value = null
  firstSaveRequestId.value = undefined
  editVersion.value = undefined
  hasConflict.value = false
  isPublished.value = false
  form.value = { ...emptyText }
  savedText.value = { ...emptyText }
  isLoading.value = false
  if (draftId === undefined) return
  if (typeof draftId !== 'string' || !/^[1-9]\d*$/.test(draftId)) {
    loadError.value = '草稿编号无效。'
    return
  }

  const controller = new AbortController()
  onCleanup(() => controller.abort())
  isLoading.value = true
  try {
    const response = await fetch(`/api/admin/posts/${draftId}`, { signal: controller.signal })
    if (!response.ok) {
      loadError.value = response.status === 401 ? '请先登录管理员账号。' : '没有找到可打开的草稿。'
      return
    }
    const post: SavedPost = await response.json()
    if (!controller.signal.aborted) useSavedPost(post)
  } catch {
    if (!controller.signal.aborted) loadError.value = '草稿加载失败，请检查网络后刷新。'
  } finally {
    if (!controller.signal.aborted) isLoading.value = false
  }
}, { immediate: true })

// 第一次保存使用 POST，拿到编号后的保存使用 PUT 更新同一条记录。
async function saveDraft() {
  if (isSaving.value || isLoading.value || isUploading.value || isPublishing.value ||
    isPublished.value || hasConflict.value || pending.value || (savedPostId.value !== null && !hasUnsavedChanges.value)) return

  const postId = savedPostId.value
  const routeRef = router.currentRoute.value
  // 第一次保存的编号随本地副本保留，响应丢失时重试同一请求。
  if (postId === null) firstSaveRequestId.value ??= crypto.randomUUID()
  const outgoing = {
    title: form.value.title.trim(),
    body: form.value.body,
    tags: parsePostTags(form.value.tags),
  }
  isSaving.value = true
  message.value = ''
  try {
    const response = await fetch(postId === null ? '/api/admin/posts' : `/api/admin/posts/${postId}`, {
      method: postId === null ? 'POST' : 'PUT',
      headers: {
        'Content-Type': 'application/json',
        ...(postId === null && firstSaveRequestId.value ? { 'Idempotency-Key': firstSaveRequestId.value } : {}),
      },
      body: JSON.stringify({ ...outgoing, expected_version: editVersion.value }),
    })

    if (response.status === 401) {
      message.value = '请在新标签页登录，再回到这里保存。'
      return
    }
    if (response.status === 422) {
      message.value = '请输入有效的标题，最多 200 个字符。'
      return
    }
    if (response.status === 404) {
      message.value = '找不到这篇草稿，请到文章管理确认状态。'
      return
    }
    if (await isEditConflict(response)) {
      hasConflict.value = true
      return
    }
    if (response.status === 409) {
      message.value = '上一次保存的草稿当前不可编辑，请到文章管理或回收站确认。'
      return
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`)

    const post: SavedPost = await response.json()
    const currentText = { ...form.value }
    clear()
    firstSaveRequestId.value = undefined
    useSavedPost(post)
    if (post.title !== outgoing.title || post.body !== outgoing.body ||
      JSON.stringify(post.tags) !== JSON.stringify(outgoing.tags)) {
      // 重试可能找回已创建但内容不同的草稿，保留这次输入供核对。
      form.value = currentText
      hasConflict.value = true
    }
    if (!currentUsername.value) void checkSession()
    message.value = hasConflict.value ? '' : '草稿已保存。'
    if (postId === null && router.currentRoute.value === routeRef) {
      await router.replace({ query: { draft: String(post.id) } })
    }
  } catch {
    message.value = '未能确认保存结果，请到文章管理检查后再重试。'
  } finally {
    isSaving.value = false
  }
}

// 发布当前编号最后一次保存的内容，表单上有新修改时先保存。
async function publishSavedDraft() {
  const postId = savedPostId.value
  if (postId === null || hasUnsavedChanges.value || hasConflict.value || pending.value || isSaving.value ||
    isUploading.value || isPublishing.value || isPublished.value) return

  isPublishing.value = true
  message.value = ''
  try {
    const response = await fetch(`/api/admin/posts/${postId}/publish?expected_version=${editVersion.value}`, {
      method: 'POST',
    })
    if (await isEditConflict(response)) {
      hasConflict.value = true
      return
    }
    if (response.status === 401) {
      message.value = '登录已失效，请重新登录后再发布。'
      return
    }
    if (response.status === 404) {
      message.value = '这篇草稿当前无法发布，请到文章管理确认状态。'
      return
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`)

    isPublished.value = true
    message.value = '文章已发布。'
  } catch {
    message.value = '未能确认发布结果，请到文章管理查看状态。'
  } finally {
    isPublishing.value = false
  }
}
// 核对后仅更换用来比较的服务器版本，当前输入继续保留。
function reviewLatest(latest: EditableDraft) {
  editVersion.value = latest.edit_version
  savedText.value = { title: latest.title, body: latest.body, tags: latest.tags.join(', ') }
  isPublished.value = latest.status === 'published'
  hasConflict.value = false
  message.value = isPublished.value
    ? '这篇文章已发布，请打开编辑文章继续处理当前修改。'
    : '已更新参考版本。需要提交当前输入时，请保存草稿。'
}
</script>

<template>
  <form class="container workspace" @submit.prevent="saveDraft">
    <div class="workspace-bar">
      <h1>{{ savedPostId === null ? '新建草稿' : isPublished ? '已发布文章' : '继续写草稿' }}</h1>
      <RouterLink class="text-link" to="/admin/login" target="_blank" rel="noopener">管理员登录</RouterLink>
    </div>
    <p v-if="isLoading" class="notice" role="status">正在加载草稿…</p>
    <p v-else-if="loadError" class="notice" role="alert">{{ loadError }}</p>
    <template v-else>
      <DraftRecoveryPrompt :pending="Boolean(pending)" :unavailable="unavailable"
        @restore="restore" @discard="clear" />
      <DraftConflictNotice v-if="hasConflict && savedPostId !== null" :post-id="savedPostId"
        @reviewed="reviewLatest" />
      <div class="editor-actions">
        <span v-if="hasUnsavedChanges">有未保存的修改</span>
        <template v-if="isPublished">
          <RouterLink class="text-link" :to="`/post/${savedPostId}`">查看已发布文章</RouterLink>
          <RouterLink class="text-link" :to="`/admin/posts/${savedPostId}/edit`">编辑文章</RouterLink>
        </template>
        <template v-else>
          <ElButton native-type="submit" :loading="isSaving"
            :disabled="hasConflict || Boolean(pending) || isPublishing || isUploading || (savedPostId !== null && !hasUnsavedChanges)">
            保存草稿
          </ElButton>
          <ElButton v-if="savedPostId !== null" native-type="button" type="primary" :loading="isPublishing"
            :disabled="hasConflict || Boolean(pending) || hasUnsavedChanges || isSaving || isUploading"
            @click="publishSavedDraft">
            发布
          </ElButton>
        </template>
      </div>
      <p v-if="message" role="status">{{ message }}</p>
      <fieldset :disabled="Boolean(pending) || isSaving || isPublishing || isPublished">
        <PostEditor v-model:title="form.title" v-model:body="form.body" v-model:tags="form.tags"
          v-model:uploading="isUploading" />
      </fieldset>
    </template>
  </form>
</template>
