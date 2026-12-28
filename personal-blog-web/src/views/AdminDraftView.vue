<!-- 新建和编辑共用的写作页：按版本保存，支持首次直接发布、更新和丢弃修改。 -->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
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
const emptyText = { title: '', body: '', tags: '', summary: '', cover: '' }
const form = ref({ ...emptyText })
const saved = ref<EditableDraft>()
const firstRequest = ref<string>()
const version = ref<number>()
const conflict = ref(false)
const busy = ref(false)
const uploading = ref(false)
const loading = ref(false)
const editorKey = ref(0)
const message = ref('')
const failure = ref('')
const published = computed(() => saved.value?.status === 'published')
const changes = computed(() => {
  const current = saved.value
  if (!current) return Object.values(form.value).some(Boolean)
  return form.value.title !== current.title || form.value.body !== current.body ||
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
    cover: post.cover, summary: post.summary,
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
  if (busy.value || uploading.value) return false
  return !changes.value || window.confirm('有未保存的修改，确定切换文章吗？')
})

watch(() => route.params.id ?? route.query.draft, async (id, _, onCleanup) => {
  if (id && id === String(saved.value?.id)) return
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
  const response = await fetch('/api/admin/posts' + path, options)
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
async function persist() {
  const id = saved.value?.id
  const outgoing = {
    ...form.value, title: form.value.title.trim(), tags: parsePostTags(form.value.tags),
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
  const input = form.value
  clear()
  firstRequest.value = undefined
  accept(result)
  if (result.title !== outgoing.title || result.body !== outgoing.body ||
      result.cover !== outgoing.cover || result.summary !== outgoing.summary ||
      JSON.stringify(result.tags) !== JSON.stringify(outgoing.tags)) {
    form.value = input
    conflict.value = true
  }
  if (!id && router.currentRoute.value === page) {
    await router.replace({ query: { draft: String(result.id) } })
  }
  message.value = conflict.value ? '已找回旧草稿，请核对。' : published.value ? '修改稿已保存。' : '草稿已保存。'
}

// 保存成功才发布，后一步失败时保留已保存的版本，可以再次点击发布。
async function execute(action: 'save' | 'publish' | 'discard') {
  if (busy.value || uploading.value || conflict.value || pending.value) return
  busy.value = true
  message.value = ''
  try {
    if (action === 'discard') {
      if (!saved.value?.has_revision || !confirm('确定丢弃修改稿和未保存的输入，并恢复公开版吗？')) return
      const restored = await write<EditableDraft>(`/${saved.value.id}/revision?expected_version=${version.value}`,
        { method: 'DELETE' })
      clear()
      accept({ ...restored, has_revision: false })
      message.value = '已恢复公开版。'
      return
    }
    if (changes.value || !saved.value) await persist()
    const post = saved.value
    if (action !== 'publish' || !post || conflict.value) return
    const command = published.value ? 'publish-update' : 'publish'
    const result = await write<Pick<EditableDraft, 'edit_version' | 'updated_at'>>(
      `/${post.id}/${command}?expected_version=${version.value}`, { method: 'POST' })
    accept({ ...post, ...result, status: 'published', has_revision: false })
    message.value = command === 'publish' ? '文章已发布。' : '更新已发布。'
    void refreshSite()
  } catch (error) {
    message.value += error instanceof TypeError ? '请求中断，请确认文章状态后重试。' : String(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="container workspace writer">
    <p v-if="loading || failure" class="notice">{{ failure || '正在加载文章…' }}</p>
    <template v-else>
      <DraftRecoveryPrompt :pending="Boolean(pending)" :unavailable="unavailable" @restore="restore" @discard="clear" />
      <DraftConflictNotice v-if="conflict && saved" :post-id="saved.id" @reviewed="reviewed" />
      <PostEditor :key="editorKey"
        v-model:title="form.title" v-model:body="form.body" v-model:tags="form.tags"
        v-model:summary="form.summary" v-model:cover="form.cover" v-model:uploading="uploading"
        :dirty="changes" :busy="busy || Boolean(pending)" :conflict="conflict" :saved="saved"
        :message="message" @action="execute" @changed="clearMessage" />
    </template>
  </section>
</template>
