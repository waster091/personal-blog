<!-- Markdown 正文组件：清理渲染后的内容，并为公开文章生成章节目录。 -->
<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import DOMPurify from 'dompurify'
import { marked } from 'marked'

const props = defineProps<{ source: string; showContents?: boolean }>()
const route = useRoute()

// 在清理后的 HTML 上识别标题，给重复标题也分配独立的锚点。
const rendered = computed(() => {
  const html = marked.parse(props.source, { async: false })
  const content = DOMPurify.sanitize(html, {
    USE_PROFILES: { html: true },
    RETURN_DOM: true,
    SANITIZE_NAMED_PROPS: true,
  })
  const headings: { id: string; text: string; level: number }[] = []
  if (!content) return { html: '', headings }
  if (props.showContents) {
    for (const heading of content.querySelectorAll('h1, h2, h3, h4, h5, h6')) {
      const text = heading.textContent.trim()
      if (!text) continue
      const id = `article-section-${headings.length + 1}`
      heading.id = id
      headings.push({ id, text, level: Number(heading.tagName.slice(1)) })
    }
  }
  return { html: content.innerHTML, headings }
})

// 直接打开带锚点的网址时，等异步获取的正文渲染完再定位。
function scrollToCurrentHeading() {
  const target = rendered.value.headings.find(heading => `#${heading.id}` === route.hash)
  if (target) document.getElementById(target.id)?.scrollIntoView()
}

watch(rendered, scrollToCurrentHeading, { flush: 'post' })
onMounted(scrollToCurrentHeading)
</script>

<template>
  <nav v-if="rendered.headings.length" class="article-contents" aria-label="文章目录">
    <h2>目录</h2>
    <ul>
      <li v-for="heading in rendered.headings" :key="heading.id"
        :style="{ marginInlineStart: `${(heading.level - 1) * 0.9}rem` }">
        <RouterLink :to="{ hash: `#${heading.id}` }">{{ heading.text }}</RouterLink>
      </li>
    </ul>
  </nav>
  <div class="prose" v-html="rendered.html"></div>
</template>

<style scoped>
.article-contents {
  margin-block: 1.5rem;
  padding: 0.75rem 1.25rem;
  border: 1px solid var(--border);
  border-radius: 0.5rem;
}

.article-contents h2 {
  margin: 0 0 0.5rem;
  font-size: 1rem;
}

.article-contents ul {
  margin: 0;
  padding-inline-start: 1.25rem;
}

.prose :deep([id^='article-section-']) {
  scroll-margin-top: 5rem;
}
</style>
