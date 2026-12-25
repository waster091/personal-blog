<!-- Markdown 正文组件：接收 Markdown 文本，转换并清理 HTML 后显示。 -->
<script setup lang="ts">
import { computed } from 'vue'
import DOMPurify from 'dompurify'
import { marked } from 'marked'

// 接收编辑页传进来的 Markdown 正文。
const props = defineProps<{ source: string }>()

// 正文变化时重新生成 HTML，并在显示前清理危险内容。
const renderedHtml = computed(() => {
  const html = marked.parse(props.source, { async: false })
  return DOMPurify.sanitize(html, { USE_PROFILES: { html: true } })
})
</script>

<template>
  <!-- 把清理后的 HTML 渲染成标题、列表、代码块和图片。 -->
  <div class="prose" v-html="renderedHtml"></div>
</template>
