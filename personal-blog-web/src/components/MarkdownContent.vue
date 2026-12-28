<!-- Markdown 正文：清理 HTML、生成目录、代码高亮和复制、图片放大。 -->
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import DOMPurify from 'dompurify'
import { marked } from 'marked'

const props = defineProps<{ source: string; showContents?: boolean }>()
const route = useRoute()
const prose = ref<HTMLElement>()
const current = ref('')
const viewer = ref<HTMLDialogElement>()
const zoom = ref('')

// 仅将代码文本切成词法单元，使用 textContent 填入节点，保留原始缩进。
const keywords = new Set(('const let var if else function return import from export default class extends ' +
  'new async await try catch finally throw for in of while switch case break continue true false null ' +
  'def as with except raise self none yield lambda pass and or not is public private static void int string ' +
  'select insert into values update set delete where join on order by group limit create table').split(' '))

function highlight(code: Element) {
  const source = code.textContent ?? ''
  if (source.length > 80000) return
  const parts = document.createDocumentFragment()
  const tokens = /\/\/[^\n]*|#[^\n]*|--[^\n]*|\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`[^`\n]*`|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b/g
  let start = 0
  for (const token of source.matchAll(tokens)) {
    const value = token[0]
    const word = /^[a-z_]/i.test(value)
    if (word && !keywords.has(value.toLowerCase())) continue
    const span = document.createElement('span')
    span.className = word ? 'keyword' : /^(\/|#|--)/.test(value) ? 'comment' : 'literal'
    span.textContent = value
    parts.append(source.slice(start, token.index), span)
    start = token.index + value.length
  }
  parts.append(source.slice(start))
  code.replaceChildren(parts)
}

const rendered = computed(() => {
  const html = marked.parse(props.source, { async: false })
  const content = DOMPurify.sanitize(html, {
    USE_PROFILES: { html: true }, RETURN_DOM: true, SANITIZE_NAMED_PROPS: true,
  })
  const headings: { id: string; text: string; level: number }[] = []
  if (!content) return { html: '', headings }
  if (props.showContents) {
    for (const heading of content.querySelectorAll('h1, h2, h3, h4, h5, h6')) {
      const text = heading.textContent.trim()
      if (!text) continue
      const id = 'article-section-' + (headings.length + 1)
      heading.id = id
      headings.push({ id, text, level: Number(heading.tagName.slice(1)) })
    }
  }
  for (const code of content.querySelectorAll('pre > code')) {
    highlight(code)
    const copy = document.createElement('button')
    copy.type = 'button'
    copy.className = 'copy-code'
    copy.textContent = '复制'
    code.before(copy)
  }
  return { html: content.innerHTML, headings }
})

// 事件委托让异步生成的正文与实时预览共用一套交互。
async function interact(event: MouseEvent) {
  const target = event.target
  if (target instanceof HTMLImageElement && target.src) {
    event.preventDefault()
    zoom.value = target.src
    viewer.value?.showModal()
  }
  if (target instanceof HTMLButtonElement && target.matches('.copy-code')) {
    const text = target.nextElementSibling?.textContent ?? ''
    try {
      await navigator.clipboard.writeText(text)
      target.textContent = '已复制'
      setTimeout(() => { target.textContent = '复制' }, 1500)
    } catch {
      window.prompt('请手动复制代码', text)
    }
  }
}

// 重复标题也有独立锚点。等待异步正文就绪后再跳转。
let headings: HTMLElement[] = []
function track() {
  let active = headings[0]?.id ?? ''
  for (const heading of headings) {
    if (heading.getBoundingClientRect().top > 110) break
    active = heading.id
  }
  if (window.scrollY + innerHeight >= document.documentElement.scrollHeight - 1) {
    active = headings.at(-1)?.id ?? active
  }
  current.value = active
}
function locate() {
  if (!props.showContents) return
  headings = Array.from(prose.value?.querySelectorAll<HTMLElement>('[id^="article-section-"]') ?? [])
  headings.find(h => '#' + h.id === route.hash)?.scrollIntoView()
  track()
}
watch(rendered, locate, { flush: 'post' })
onMounted(() => {
  locate()
  if (props.showContents) window.addEventListener('scroll', track, { passive: true })
})
onUnmounted(() => window.removeEventListener('scroll', track))
</script>

<template>
  <div ref="prose" class="prose" v-html="rendered.html" @click="interact"></div>
  <nav v-if="rendered.headings.length" class="article-contents stack" aria-label="文章目录">
    <strong>文章目录</strong>
    <RouterLink v-for="heading in rendered.headings" :key="heading.id" :to="{ hash: '#' + heading.id }"
      :aria-current="heading.id === current ? 'location' : undefined"
      :style="{ marginInlineStart: (heading.level - 1) * 0.7 + 'rem' }">
      {{ heading.text }}
    </RouterLink>
  </nav>
  <dialog class="paper panel" ref="viewer" @click="viewer?.close()" aria-label="图片预览">
    <button type="button">关闭</button>
    <img v-if="zoom" :src="zoom" style="display:block;max-width:85vw;max-height:80vh" alt="放大预览" />
  </dialog>
</template>

<style scoped>
.article-contents {
  position: sticky;
  top: 100px;
  max-height: calc(100vh - 124px);
  overflow-y: auto;
  grid-column: 2;
  grid-row: 1 / span 3;
}
.article-contents a { color: var(--muted); text-decoration: none }
.article-contents a[aria-current] { color: var(--accent); font-weight: 700 }
.prose :deep([id^='article-section-']) { scroll-margin-top: 90px }
.prose :deep(img) { cursor: zoom-in }
.prose :deep(.copy-code) { float: right; cursor: pointer }
.prose :deep(.keyword) { color: #214b9c; font-weight: 600 }
.prose :deep(.literal) { color: #96430e }
.prose :deep(.comment) { color: #32704b }
</style>
