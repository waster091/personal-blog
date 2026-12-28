<!-- 通用文章编辑器：编辑标题、标签和 Markdown 正文，支持图片上传和实时预览。 -->
<script setup lang="ts">
import { computed, ref } from 'vue'
import MarkdownContent from './MarkdownContent.vue'
import WritingAssistant from './WritingAssistant.vue'

// 把表单内容同步给新建页和编辑页，由它们负责保存文章。
const title = defineModel<string>('title', { required: true })
const tags = defineModel<string>('tags', { required: true })
const body = defineModel<string>('body', { required: true })

// 记录上传进度和错误，上传期间禁止重复选择文件。
const maxImageSize = 5 * 1024 * 1024
// 将上传状态同步给父页面，让保存、发布和丢弃都能等待上传结束。
const isUploading = defineModel<boolean>('uploading', { required: true })
const uploadError = ref('')

// 只替换预览里的图片地址，让管理员能看到尚未发布的配图。
const previewBody = computed(() =>
  body.value.replace(
    /(!\[[^\]]*\]\()\/api\/images\/([a-f0-9-]+\.(?:png|jpg|webp))\)/g,
    '$1/api/admin/images/$2)',
  ),
)

// 把选中的文件发给 FastAPI，成功后将图片链接追加到 Markdown 正文。
async function uploadImage(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]

  // 清空选择，方便失败后重选同一张图。
  input.value = ''
  if (!file || isUploading.value) return

  uploadError.value = ''

  if (file.size > maxImageSize) {
    uploadError.value = '单张图片不能超过 5 MiB。'
    return
  }

  isUploading.value = true
  try {
    const response = await fetch('/api/admin/images', {
      method: 'POST',
      body: file,
    })

    if (!response.ok) {
      const result: { detail?: string } = await response.json().catch(() => ({}))
      uploadError.value = result.detail || '上传失败，请稍后重试。'
      return
    }

    const image: { url: string } = await response.json()
    const separator = body.value ? '\n\n' : ''
    body.value += `${separator}![文章配图](${image.url})`
  } catch {
    uploadError.value = '未能完成上传，请检查后端连接后重试。'
  } finally {
    isUploading.value = false
  }
}
</script>

<template>
  <div class="editor paper">
    <input
      v-model="title"
      class="editor-title"
      placeholder="输入文章标题"
      aria-label="标题"
      maxlength="200"
      required
    />

    <!-- 写作助手紧跟标题，打开编辑器时就能看到。 -->
    <WritingAssistant v-model:title="title" v-model:body="body" v-model:tags="tags" />

    <label class="pane-label" for="post-tags">标签</label>
    <input id="post-tags" v-model="tags" placeholder="比如 Vue，部署（用逗号分隔）" />

    <!-- 选择本地图片后开始上传，并显示进度或错误。 -->
    <label class="pane-label" for="post-image">上传图片</label>
    <input
      id="post-image"
      type="file"
      accept="image/png,image/jpeg,image/webp"
      :disabled="isUploading"
      @change="uploadImage"
    />
    <p v-if="isUploading" role="status">正在上传图片…</p>
    <p v-if="uploadError" role="alert">{{ uploadError }}</p>

    <div class="editor-split">
      <div>
        <label class="pane-label" for="post-body">Markdown 正文</label>
        <textarea
          id="post-body"
          v-model="body"
          placeholder="从这里开始写作…"
          rows="14"
        ></textarea>
      </div>

      <!-- 用和公开文章相同的组件渲染预览。 -->
      <section>
        <h2 class="pane-label">实时预览</h2>
        <MarkdownContent :source="previewBody" />
      </section>
    </div>

  </div>
</template>