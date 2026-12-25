<!-- 公开阅读页：按文章编号取回正文，统一显示 Markdown 排版。 -->
<script setup lang="ts">
import { Back } from '@element-plus/icons-vue'
import { ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
// 导入同一个 Markdown 组件，让公开正文和编辑预览使用相同的渲染规则。
import MarkdownContent from '../components/MarkdownContent.vue'
type Post = {
  id: number
  title: string
  body: string
}

const route = useRoute()
const post = ref<Post | null>(null)
const message = ref('')

// 切换文章时取消上一条请求，避免较慢的响应覆盖新内容。
watch(
  () => route.params.id,
  async (id, _previousId, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())

    post.value = null
    message.value = '正在加载文章…'

    try {
      const response = await fetch(`/api/posts/${id}`, {
        signal: controller.signal,
      })

      if (response.status === 404) {
        message.value = '没有找到这篇文章。'
        return
      }

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }

      post.value = await response.json()
      message.value = ''
    } catch (error) {
      if (controller.signal.aborted) return

      message.value = '文章加载失败，请稍后重试。'
      console.error(error)
    }
  },
  { immediate: true },
)
</script>

<template>
  <div class="container reading">
    <RouterLink class="back-link" to="/"><Back aria-hidden="true" />返回首页</RouterLink>
    <article v-if="post" class="paper">
      <h1>{{ post.title }}</h1>
      <MarkdownContent :source="post.body" />
    </article>
    <p v-else class="notice" role="status">{{ message }}</p>
  </div>
</template>
