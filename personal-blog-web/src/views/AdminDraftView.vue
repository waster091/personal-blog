<!-- 新建和编辑共用的写作页：按版本保存，支持首次直接发布、更新和丢弃修改。 -->
<script setup lang="ts">
import { adminFetch, confirmAction, notice } from '../interaction'
import { ElSkeleton } from 'element-plus/es/components/skeleton/index'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import PostEditor from '../components/PostEditor.vue'
import DraftRecoveryPrompt from '../components/DraftRecoveryPrompt.vue'
import DraftConflictNotice from '../components/DraftConflictNotice.vue'
import { isEditConflict, type EditableDraft } from '../draftEditing'
import { parsePostTags } from '../postTags'
import { useAdminSession } from '../composables/useAdminSession'
import { useLocalDraftRecovery } from '../composables/useLocalDraftRecovery'
import { useUnsavedChangesWarning } from '../composables/useUnsavedChangesWarning'
import { api, refreshSite } from '../site'

const route = useRoute()
const router = useRouter()
const { currentUsername } = useAdminSession()
const emptyText = { title: '', body: '', tags: '', summary: '', cover: '', category_id: null as number | null }
const form = ref({ ...emptyText })
const saved = ref<EditableDraft>()
const firstRequest = ref<string>()
const version = ref<number>()
const conflict = ref(false)
const busy = ref(false)
const saving = ref(false)
const retryLoad = ref(0)
let autoTimer: number | undefined
let lastInput = 0
let active = true
let autoFailed = false
onBeforeUnmount(() => {
  active = false
  clearTimeout(autoTimer)
})
const uploading = ref(false)
const loading = ref(false)
const editorKey = ref(0)
const message = ref('')
const failure = ref('')
const published = computed(() => saved.value?.status === 'published')
const changes = computed(() => {
  const current = saved.value
  if (!current) return Object.values(form.value).some(Boolean)
  return form.value.category_id !== current.category_id || form.value.title.trim() !== current.title || form.value.body !== current.body ||
    form.value.cover !== current.cover || form.value.summary !== current.summary ||
    JSON.stringify(parsePostTags(form.value.tags)) !== JSON.stringify(current.tags)
})

useUnsavedChangesWarning(changes)

// 按作者和文章编号分开保存副本，冲突时保留输入与旧版本号供核对。
const key = computed(() => !loading.value && !failure.value && currentUsername.value
  ? `blog-draft:${currentUsername.value}:${saved.value?.id ?? 'new'}` : null)
const { pending, unavailable, restore, clear } = useLocalDraftRecovery(
  key,
  computed(() => ({
    ...form.value, editVersion: version.value, requestId: firstRequest.value, requiresReview: conflict.value,
  })),
  changes,
  ({ editVersion, requestId, requiresReview, ...text }) => {
    form.value = text
    version.value = editVersion ?? version.value
    if (!saved.value) firstRequest.value = requestId
    conflict.value = Boolean(requiresReview)
  },
)

function clearMessage() {
  if (changes.value && !busy.value) message.value = ''
}

function accept(post: EditableDraft) {
  saved.value = post
  version.value = post.edit_version
  form.value = {
    title: post.title, body: post.body, tags: post.tags.join(', '),
    cover: post.cover, summary: post.summary, category_id: post.category_id,
  }
}

function reviewed(latest: EditableDraft) {
  saved.value = latest
  version.value = latest.edit_version
  conflict.value = false
  message.value = '已更新参考版本，当前输入已保留。'
}

// 兼容原先新建页的 ?draft= 编号和 /posts/:id/edit 两种地址。
onBeforeRouteUpdate((to, from) => {
  if (to.path === from.path && to.query.draft === from.query.draft) return
  if (saved.value && to.path === from.path && to.query.draft === String(saved.value.id)) return
  if (busy.value || saving.value || uploading.value) return false
  return !changes.value || confirmAction('有未保存的修改，确定切换文章吗？')
})

watch([() => route.params.id ?? route.query.draft, retryLoad], async ([id], _, onCleanup) => {
  if (id && id === String(saved.value?.id)) return
  clearTimeout(autoTimer)
  autoFailed = false
  editorKey.value++
  saved.value = undefined
  firstRequest.value = undefined
  version.value = undefined
  conflict.value = false
  loading.value = false
  message.value = ''
  failure.value = ''
  form.value = { ...emptyText }
  if (id === undefined) return
  if (typeof id !== 'string' || !/^[1-9]\d*$/.test(id)) {
    failure.value = '文章编号无效。'
    return
  }
  const request = new AbortController()
  onCleanup(() => request.abort())
  loading.value = true
  try {
    const data = await api<EditableDraft>('admin/posts/' + id, { signal: request.signal })
    if (!request.signal.aborted) accept(data)
  } catch (error) {
    if (!request.signal.aborted) failure.value = String(error)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}, { immediate: true })

// 版本冲突交给核对面板处理，其余失败保留本地内容。
async function write<T>(path: string, options: RequestInit): Promise<T> {
  const response = await adminFetch('/api/admin/posts' + path, options)
  if (await isEditConflict(response)) {
    conflict.value = true
    throw Error('请核对服务器版本。')
  }
  if (response.status === 401) throw Error('请在新标签页登录后再重试。')
  if (response.status === 422) throw Error('请检查标题、摘要与封面。')
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw Error(typeof data?.detail === 'string' ? data.detail : '请求失败，请检查文章状态。')
  }
  return response.json()
}

// 首次请求重试使用同一编号。若找回的草稿和本次输入不同，停止发布并展示冲突。
async function persist(auto = false, restoreId?: number) {
  const before = JSON.stringify(form.value)
  const id = saved.value?.id
  const outgoing = {
    ...form.value, auto, restore_id: restoreId, title: form.value.title.trim(), tags: parsePostTags(form.value.tags),
    expected_version: version.value,
  }
  if (!outgoing.title) throw Error('请输入文章标题。')
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (!id) {
    firstRequest.value ??= crypto.randomUUID()
    headers['Idempotency-Key'] = firstRequest.value
  }
  const page = router.currentRoute.value
  const result = await write<EditableDraft>(id ? '/' + id : '', {
    method: id ? 'PUT' : 'POST', headers, body: JSON.stringify(outgoing),
  })
  if (!active) return
  const input = form.value
  const typedDuringSave = JSON.stringify(input) !== before
  clear()
  firstRequest.value = undefined
  saved.value = result
  version.value = result.edit_version
  if (!typedDuringSave && !auto) accept(result)
  if (!restoreId && (result.category_id !== outgoing.category_id || result.title !== outgoing.title || result.body !== outgoing.body ||
      result.cover !== outgoing.cover || result.summary !== outgoing.summary ||
      JSON.stringify(result.tags) !== JSON.stringify(outgoing.tags))) {
    form.value = input
    conflict.value = true
  }
  if (!id && router.currentRoute.value === page) {
    await router.replace({ query: { draft: String(result.id) } })
  }
  if (conflict.value) message.value = '已找回旧草稿，请核对。'
  else if (typedDuringSave) message.value = '上次保存成功，正在编辑新内容。'
  else if (restoreId) message.value = '已恢复历史版本。'
  else if (auto) message.value = '已自动保存。'
  else message.value = published.value ? '修改稿已保存。' : '草稿已保存。'
}

// 每次输入重新计时。上一请求完成后，只保存当前最新的输入。
function queueSave() {
  clearTimeout(autoTimer)
  if (!active || !changes.value || !form.value.title.trim() || autoFailed ||
      busy.value || saving.value || uploading.value || pending.value || conflict.value || loading.value) return
  autoTimer = window.setTimeout(() => void execute('auto'), Math.max(0, lastInput + 3000 - Date.now()))
}
watch(form, () => {
  lastInput = Date.now()
  autoFailed = false
  queueSave()
}, { deep: true, flush: 'post' })
watch([uploading, pending, conflict], queueSave, { flush: 'post' })

// 保存成功才发布，后一步失败时保留已保存的版本，可以再次点击发布。
async function execute(action: 'save' | 'publish' | 'discard' | 'restore' | 'auto', restoreId?: number) {
  if (saving.value || !active) return
  clearTimeout(autoTimer)
  if (busy.value || uploading.value || conflict.value || pending.value) return
  if (action === 'auto' && (!changes.value || !form.value.title.trim())) return
  saving.value = action === 'auto' || action === 'save'
  busy.value = !saving.value
  autoFailed = false
  message.value = ''
  try {
    if (action === 'discard') {
      if (!saved.value?.has_revision || !await confirmAction('确定丢弃修改稿、未保存输入和预约，并恢复公开版吗？')) return
      const restored = await write<EditableDraft>(`/${saved.value.id}/revision?expected_version=${version.value}`,
        { method: 'DELETE' })
      clear()
      accept({ ...restored, has_revision: false })
      message.value = '已恢复公开版。'
      return
    }
    if (action === 'publish' && saved.value?.due_at &&
        !await confirmAction('立即发布当前内容并取消原预约？')) return
    // 恢复时把当前输入和历史编号一次发送，由后端在同一事务内留档并恢复。
    if (action === 'restore' && restoreId) await persist(false, restoreId)
    else if (changes.value || !saved.value || action === 'save') await persist(action === 'auto')
    if (!active || conflict.value) return
    if (action === 'save' || action === 'restore') notice.success(message.value)
    const post = saved.value
    if (action !== 'publish' || !post || conflict.value || changes.value) return
    const command = published.value ? 'publish-update' : 'publish'
    const result = await write<Pick<EditableDraft, 'edit_version' | 'updated_at'>>(
      `/${post.id}/${command}?expected_version=${version.value}`, { method: 'POST' })
    accept({ ...post, ...result, status: 'published', has_revision: false })
    message.value = command === 'publish' ? '文章已发布。' : '更新已发布。'
    notice.success(message.value)
    void refreshSite()
  } catch (error) {
    autoFailed = true
    message.value += error instanceof TypeError ? '请求中断，请确认文章状态后重试。' : String(error)
  } finally {
    busy.value = false
    saving.value = false
    queueSave()
  }
}
</script>

<template>
  <section class="container workspace writer">
    <ElSkeleton v-if="loading" animated :rows="8" />
    <p v-else-if="failure" class="notice">{{ failure }} <button @click="retryLoad++">重试</button></p>
    <template v-else>
      <DraftRecoveryPrompt :pending="Boolean(pending)" :unavailable="unavailable" @restore="restore" @discard="clear" />
      <DraftConflictNotice v-if="conflict && saved" :post-id="saved.id" @reviewed="reviewed" />
      <PostEditor :key="editorKey"
        v-model:title="form.title" v-model:body="form.body" v-model:tags="form.tags"
        v-model:category="form.category_id" :saving="saving"
        v-model:summary="form.summary" v-model:cover="form.cover" v-model:uploading="uploading"
        :dirty="changes" :busy="busy || Boolean(pending)" :conflict="conflict" :saved="saved"
        :message="message" @action="execute" @changed="clearMessage" />
    </template>
  </section>
</template>
