<!-- 新建草稿页：收集标题和正文，调用后台接口，并显示保存结果。 -->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { parsePostTags } from '../postTags'
import PostEditor from '../components/PostEditor.vue'
import { ElButton } from 'element-plus/es/components/button/index'
import { useUnsavedChangesWarning } from '../composables/useUnsavedChangesWarning'

// 记录表单内容和首次保存的结果。
const title = ref('')
const body = ref('')
const tags = ref('')
const isSaving = ref(false)
const isUploading = ref(false)
const isPublishing = ref(false)
const isPublished = ref(false)
const savedPostId = ref<number | null>(null)
const message = ref('')
// 首次保存前，只要标题或正文有输入，就提醒用户先保存。
const hasUnsavedChanges = computed(() =>
  savedPostId.value === null && (title.value !== '' || body.value !== '' || tags.value.trim() !== ''),
)

// 保存成功后会拿到文章编号，离开提醒随即关闭。
useUnsavedChangesWarning(hasUnsavedChanges)
// 把当前表单作为新草稿发送给 FastAPI。
async function saveDraft() {
    if (isSaving.value || isUploading.value || savedPostId.value !== null) return

    isSaving.value = true
    message.value = ''

    try {
        const response = await fetch('/api/admin/posts', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                title: title.value.trim(),
                body: body.value,
                tags: parsePostTags(tags.value),
            }),
        })

        // 会话失效时保留输入，方便重新登录后重试。
        if (response.status === 401) {
            message.value = '请在新标签页登录，再回到这里保存。'
            return
        }

        if (response.status === 422) {
            message.value = '请输入有效的标题，最多 200 个字符。'
            return
        }

        if (response.status !== 201) {
            throw new Error(`HTTP ${response.status}`)
        }

        // 记录已创建的文章编号，这张表单的首次保存到此完成。
        const post = await response.json()
        savedPostId.value = post.id
        message.value = `草稿已保存，文章编号为 ${post.id}。`
    } catch (error) {
        message.value = '未能确认保存结果，请先检查网络请求。'
        console.error(error)
    } finally {
        isSaving.value = false
    }
}
// 草稿保存成功后，使用返回的编号直接发布当前文章。
async function publishSavedDraft() {
    const postId = savedPostId.value
    if (postId === null || isUploading.value || isPublishing.value || isPublished.value) return

    isPublishing.value = true
    message.value = ''
    try {
        const response = await fetch(`/api/admin/posts/${postId}/publish`, { method: 'POST' })
        if (!response.ok) {
            message.value = response.status === 401
                ? '登录已失效，请重新登录后再发布。'
                : '发布失败，请到文章管理确认草稿状态。'
            return
        }

        isPublished.value = true
        message.value = '文章已发布。'
    } catch {
        message.value = '未能确认发布结果，请到文章管理查看状态。'
    } finally {
        isPublishing.value = false
    }
}
</script>

<template>
  <form class="container workspace" @submit.prevent="saveDraft">
    <div class="workspace-bar">
      <h1>新建草稿</h1>
      <RouterLink class="text-link" to="/admin/login" target="_blank" rel="noopener">管理员登录</RouterLink>
      <!-- 保存后留在原页面发布，发布成功后可以直接查看公开文章。 -->
      <ElButton v-if="savedPostId === null" native-type="submit" type="primary"
        :loading="isSaving" :disabled="isUploading">保存草稿</ElButton>
      <RouterLink v-else-if="isPublished" class="write-link" :to="`/post/${savedPostId}`">
        查看文章
      </RouterLink>
      <template v-else>
        <ElButton native-type="button" type="primary" :loading="isPublishing"
          :disabled="isUploading || isPublishing" @click="publishSavedDraft">发布</ElButton>
        <RouterLink v-if="!isPublishing" class="write-link" :to="`/admin/posts/${savedPostId}/edit`">
          打开草稿
        </RouterLink>
      </template>
    </div>
    <p v-if="message" role="status">{{ message }}</p>
    <!-- 保存成功后锁定表单，通过编辑入口继续修改同一条记录。 -->
    <fieldset :disabled="isSaving || savedPostId !== null">
      <PostEditor v-model:title="title" v-model:body="body" v-model:tags="tags" v-model:uploading="isUploading" />
    </fieldset>
  </form>
</template>
