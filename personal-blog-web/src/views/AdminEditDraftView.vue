<!-- 后台文章编辑页：读取文章和修改稿，手动保存，并提交首次发布或发布更新。 -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteUpdate, RouterLink, useRoute } from 'vue-router'
import { parsePostTags } from '../postTags'
import PostEditor from '../components/PostEditor.vue'
import DraftRecoveryPrompt from '../components/DraftRecoveryPrompt.vue'
import DraftConflictNotice from '../components/DraftConflictNotice.vue'
import { isEditConflict, type EditableDraft } from '../draftEditing'
import { useAdminSession } from '../composables/useAdminSession'
import { useLocalDraftRecovery } from '../composables/useLocalDraftRecovery'
import { ElButton } from 'element-plus/es/components/button/index'
import { useUnsavedChangesWarning } from '../composables/useUnsavedChangesWarning'

type Draft = EditableDraft

const route = useRoute()
const { currentUsername, checkSession } = useAdminSession()
const draft = ref<Draft | null>(null)
const tags = ref('')
const hasConflict = ref(false)
// 保留数据库里最后一次确认的标题和正文，用来对照当前输入。
const savedDraft = ref<Draft | null>(null)

// 标题或正文和已保存的版本不同时，提示先保存。
const hasUnsavedChanges = computed(() => {
    if (!draft.value || !savedDraft.value) return false

    return (
        draft.value.title !== savedDraft.value.title ||
        draft.value.body !== savedDraft.value.body ||
        JSON.stringify(parsePostTags(tags.value)) !== JSON.stringify(savedDraft.value.tags ?? [])
    )
})

// 在页面初始化时注册离开提醒，保存成功后由计算属性解除提醒。
useUnsavedChangesWarning(hasUnsavedChanges)
onBeforeRouteUpdate((to, from) => {
    if (to.params.id === from.params.id) return
    if (isSaving.value || isPublishing.value || isDiscarding.value || isUploading.value) return false
    return !hasUnsavedChanges.value || window.confirm('还有未保存的修改，确定打开另一篇文章吗？')
})

// 文章加载后按编号读取浏览器里的未保存副本。
const recoveryKey = computed(() => draft.value && currentUsername.value
    ? `blog-draft:${currentUsername.value}:${draft.value.id}`
    : null,
)
const { pending, unavailable, restore, clear } = useLocalDraftRecovery(
    recoveryKey,
    computed(() => ({
        title: draft.value?.title ?? '',
        body: draft.value?.body ?? '',
        tags: tags.value,
        editVersion: draft.value?.edit_version,
        requiresReview: hasConflict.value,
    })),
    hasUnsavedChanges,
    (text) => {
        if (!draft.value) return
        draft.value.title = text.title
        draft.value.body = text.body
        tags.value = text.tags
        if (text.editVersion !== undefined) draft.value.edit_version = text.editVersion
        hasConflict.value = Boolean(text.requiresReview)
    },
)

const isLoading = ref(false)
const message = ref('')

// 按网址里的编号读取草稿，并区分未登录、草稿不存在和请求失败。
async function loadDraft() {
    isLoading.value = true
    message.value = ''

    try {
        const postId = route.params.id
        const response = await fetch(`/api/admin/posts/${postId}`)

        if (response.status === 401) {
            message.value = '请先登录管理员账号。'
            return
        }

        if (response.status === 404) {
            message.value = '没有找到这篇文章。'
            return
        }

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`)
        }

        // 把后端返回的 JSON 放进响应式变量，Vue 会更新表单。
        draft.value = await response.json()
        tags.value = draft.value?.tags?.join(', ') ?? ''
        // 复制后端确认的数据，避免编辑表单时把对照版本一起改掉。
        savedDraft.value = draft.value ? { ...draft.value } : null
    } catch (error) {
        message.value = '草稿加载失败，请检查网络请求。'
        console.error(error)
    } finally {
        isLoading.value = false
    }
}

// 页面打开时加载一次草稿。
onMounted(loadDraft)
// 记录保存进度和结果，和加载草稿时的提示分开。
const isSaving = ref(false)
const isUploading = ref(false)
const saveMessage = ref('')

// 把编辑后的标题和正文保存到当前草稿。
async function saveDraft() {
    const currentDraft = draft.value
    if (!currentDraft || hasConflict.value || pending.value || isUploading.value || isDiscarding.value || isSaving.value || isPublishing.value || publishedPostId.value !== null) return

    isSaving.value = true
    saveMessage.value = ''
    publishMessage.value = ''

    try {
        // 用已有草稿的编号发送 PUT 请求，更新同一篇文章。
        const response = await fetch(`/api/admin/posts/${currentDraft.id}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                title: currentDraft.title.trim(),
                body: currentDraft.body,
                tags: parsePostTags(tags.value),
                expected_version: currentDraft.edit_version,
            }),
        })

        if (await isEditConflict(response)) {
            hasConflict.value = true
            return
        }

        // 保存失败时保留表单里的修改，让你修正或重试。
        if (response.status === 401) {
            saveMessage.value = '登录已失效，请在新标签页重新登录后再保存。'
            return
        }

        if (response.status === 404) {
            saveMessage.value = '没有找到这篇文章。'
            return
        }

        if (response.status === 422) {
            saveMessage.value = '请输入有效的标题，最多 200 个字符。'
            return
        }

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`)
        }

        // 数据库确认保存后清除本地副本，并使用返回的内容更新表单。
        const saved: Draft = await response.json()
        clear()
        draft.value = saved
        if (!currentUsername.value) void checkSession()
        tags.value = draft.value?.tags?.join(', ') ?? ''
        // 复制后端确认的数据，避免编辑表单时把对照版本一起改掉。
        savedDraft.value = draft.value ? { ...draft.value } : null
        saveMessage.value = currentDraft.status === 'published' ? '修改稿已保存。' : '草稿已保存。'
    } catch (error) {
        saveMessage.value = '未能确认保存结果，请检查网络请求后重试。'
        console.error(error)
    } finally {
        isSaving.value = false
    }
}
// 记录发布进度和结果，防止重复提交。
const isPublishing = ref(false)
const publishedPostId = ref<number | null>(null)
const publishMessage = ref('')

// 发布数据库里已保存的草稿，成功后记录公开文章编号。
async function publishDraft() {
    const currentDraft = draft.value
    if (!currentDraft || hasConflict.value || pending.value || isUploading.value || isDiscarding.value || hasUnsavedChanges.value || isSaving.value ||
        isPublishing.value || publishedPostId.value !== null) return

    isPublishing.value = true
    saveMessage.value = ''
    publishMessage.value = ''

    try {
        // 已发布文章应用修改稿，普通草稿走首次发布接口。
        const action = currentDraft.status === 'published' ? 'publish-update' : 'publish'
        const response = await fetch(`/api/admin/posts/${currentDraft.id}/${action}?expected_version=${currentDraft.edit_version}`, {
            method: 'POST',
        })

        if (await isEditConflict(response)) {
            hasConflict.value = true
            return
        }

        // 当前公开版没有待发布的修改，先编辑并保存一份修改稿。
        if (response.status === 409) {
            publishMessage.value = '还没有修改稿，请先修改内容并保存。'
            return
        }

        if (response.status === 401) {
            publishMessage.value = '登录已失效，请重新登录后再发布。'
            return
        }

        if (response.status === 404) {
            publishMessage.value = '当前文章无法发布，请回后台列表确认状态。'
            return
        }

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`)
        }

        publishedPostId.value = currentDraft.id
        // 区分首次发布和发布更新的成功提示。
        publishMessage.value = action === 'publish-update' ? '文章更新已发布。' : '文章已发布。'
    } catch (error) {
        publishMessage.value = '未能确认发布结果，请到后台列表查看文章状态。'
        console.error(error)
    } finally {
        isPublishing.value = false
    }
}
// 记录丢弃请求的进度，用来锁定编辑表单。
const isDiscarding = ref(false)

// 删除已保存的修改稿，并把编辑器恢复到当前公开版。
async function discardRevision() {
    const currentDraft = draft.value
    if (!currentDraft?.has_revision || hasConflict.value || pending.value || isUploading.value || isDiscarding.value || isSaving.value || isPublishing.value) return

    if (!window.confirm('确定丢弃待发布修改吗？当前表单中未保存的输入也会清除。')) return

    isDiscarding.value = true
    saveMessage.value = ''
    publishMessage.value = ''

    try {
        const response = await fetch(`/api/admin/posts/${currentDraft.id}/revision?expected_version=${currentDraft.edit_version}`, {
            method: 'DELETE',
        })

        if (await isEditConflict(response)) {
            hasConflict.value = true
            return
        }

        if (response.status === 401) {
            saveMessage.value = '登录已失效，请重新登录后再试。'
            return
        }

        if (!response.ok) {
            saveMessage.value = '丢弃失败，请到后台列表确认文章状态。'
            return
        }

        // 丢弃接口返回公开版的编号、标题、正文和状态。
        const publicPost: Omit<Draft, 'has_revision'> = await response.json()

        // 补上修改稿状态，得到一份字段齐全的编辑数据。
        const restoredDraft: Draft = { ...publicPost, has_revision: false }

        // 表单和保存记录各用一份副本，后续编辑时仍能检测未保存的修改。
        clear()
        draft.value = restoredDraft
        tags.value = restoredDraft.tags?.join(', ') ?? ''
        savedDraft.value = { ...restoredDraft }
        saveMessage.value = '修改稿已丢弃，已恢复当前公开版。'
    } catch {
        saveMessage.value = '未能确认丢弃结果，请检查网络后重试。'
    } finally {
        isDiscarding.value = false
    }
}
// 对照最新版后保留正在编辑的内容，保存时仍会检查是否又发生改动。
function reviewLatest(latest: EditableDraft) {
    if (!draft.value) return
    draft.value.edit_version = latest.edit_version
    draft.value.status = latest.status
    draft.value.has_revision = latest.has_revision
    savedDraft.value = { ...latest }
    hasConflict.value = false
    saveMessage.value = '已更新参考版本。需要提交当前输入时，请先保存。'
}
</script>

<template>
    <section class="container workspace">
        <div class="workspace-bar">
            <h1>{{ draft?.status === 'published' ? '编辑文章' : '编辑草稿' }}</h1>
            <RouterLink class="text-link" to="/admin/login" target="_blank" rel="noopener">管理员登录</RouterLink>
        </div>
        <p v-if="isLoading" class="notice" role="status">正在加载文章…</p>
        <p v-else-if="message" class="notice" role="status">{{ message }}</p>

        <!-- 分开保存与发布操作。在有未保存修改时禁用发布。 -->
        <form v-else-if="draft" @submit.prevent="saveDraft">
            <DraftRecoveryPrompt :pending="Boolean(pending)" :unavailable="unavailable"
                @restore="restore" @discard="clear" />
            <DraftConflictNotice v-if="hasConflict" :post-id="draft.id" @reviewed="reviewLatest" />
            <fieldset :disabled="Boolean(pending) || isSaving || isPublishing || isDiscarding || publishedPostId !== null">
                <div v-if="publishedPostId === null" class="editor-actions">
                    <span v-if="hasUnsavedChanges">有未保存的修改</span>
                    <ElButton native-type="submit" :loading="isSaving" :disabled="hasConflict || isPublishing || isUploading">
                        {{ draft.status === 'published' ? '保存修改稿' : '保存草稿' }}
                    </ElButton>
                    <ElButton native-type="button" type="primary" :loading="isPublishing" :disabled="hasConflict || hasUnsavedChanges || isSaving || isUploading"
                        @click="publishDraft">
                        {{ draft.status === 'published' ? '发布更新' : '发布' }}
                    </ElButton>
                    <!-- 已发布文章有修改稿时，才显示丢弃按钮。 -->
                    <ElButton v-if="draft.status === 'published' && draft.has_revision" native-type="button"
                        :loading="isDiscarding" :disabled="hasConflict || isUploading" @click="discardRevision">
                        丢弃待发布修改
                    </ElButton>
                </div>
                <p v-if="publishMessage || saveMessage" role="status">{{ publishMessage || saveMessage }}</p>
                <RouterLink v-if="publishedPostId !== null" class="back-link" :to="`/post/${publishedPostId}`">
                    查看已发布文章 →
                </RouterLink>
                <!-- 再次编辑时清除上一次提交的结果。 -->
                <PostEditor v-model:title="draft.title" v-model:body="draft.body" v-model:tags="tags" v-model:uploading="isUploading"
                    @input="saveMessage = ''; publishMessage = ''" />
            </fieldset>
        </form>
    </section>
</template>
