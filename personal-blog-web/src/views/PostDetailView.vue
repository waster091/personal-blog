<!-- 文章详情：正文优先显示，推荐和阅读计数异步加载。 -->
<script setup lang="ts">
import ErrorPanel from '../components/ErrorPanel.vue'
import { ElSkeleton } from 'element-plus/es/components/skeleton/index'
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import MarkdownContent from '../components/MarkdownContent.vue'
import { api, minutes, send } from '../site'
import { formatPostDate } from '../formatPostDate'

type Link = { id: number; title: string }
type Post = Link & { body: string; cover: string; tags: string[]; views: number; published_at: string | null }
type Links = { previous: Link | null; next: Link | null; related: Link[] | null }
const route = useRoute()
const privatePage = Boolean(route.meta.private)
const id = route.params.id
const errorCode = ref(0)
const post = ref<Post>()
const links = ref<Links>()
const message = ref('正在加载文章…')
const feedback = ref('')
const progress = ref(0)
const article = ref<HTMLElement>()
const controller = new AbortController()

// 同一浏览器共用一个匿名编号。存储不可用时跳过统计，正文照常阅读。
async function countRead(entry: Post) {
  try {
    let reader = localStorage.getItem('blog-reader')
    if (!reader) {
      reader = crypto.randomUUID()
      localStorage.setItem('blog-reader', reader)
    }
    const result = await send<{ counted: boolean }>('admin/reads/' + entry.id, { reader }, 'POST')
    if (result.counted) entry.views++
  } catch {
    // 统计服务故障时仍显示详情接口返回的累计值。
  }
}

function track() {
  if (!article.value) return
  const rect = article.value.getBoundingClientRect()
  const length = rect.height - window.innerHeight + 90
  progress.value = length <= 0 ? 100 : Math.min(100, Math.max(0, (90 - rect.top) / length * 100))
}
function top() {
  window.scrollTo({ top: 0, behavior: 'smooth' })
}
async function share(native: boolean) {
  const url = location.href
  try {
    if (native && navigator.share) {
      await navigator.share({ title: post.value?.title, url })
    } else {
      await navigator.clipboard.writeText(url)
      feedback.value = '已复制链接'
    }
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') return
    window.prompt('复制文章链接', url)
  }
}

const observer = new ResizeObserver(track)
onMounted(async () => {
  const options = { signal: controller.signal }
  try {
    if (!/^[1-9]\d*$/.test(String(id))) {
      errorCode.value = 404
      message.value = ''
      return
    }
    post.value = await api<Post>((privatePage ? 'admin/read/' : 'posts/') + id, options)
    if (privatePage) post.value.body = post.value.body.replaceAll('](/api/images/', '](/api/admin/images/')
    if (controller.signal.aborted) return
    if (!privatePage) void countRead(post.value)
    if (!privatePage) void api<Links>('posts/' + id + '/links', options).then(data => { links.value = data }).catch(() => {
      feedback.value = '推荐暂时无法加载'
    })
    await nextTick()
    if (article.value) observer.observe(article.value)
    window.addEventListener('scroll', track, { passive: true, ...options })
    track()
  } catch (error) {
    errorCode.value = (error as { status?: number }).status === 404 ? 404 : 500
    message.value = String(error)
  }
})
onUnmounted(() => {
  observer.disconnect()
  controller.abort()
})
</script>
<template>
  <div v-if="post" class="container detail-layout">
    <progress :value="progress" max="100" aria-label="阅读进度"></progress>
    <aside class="stack reader-actions">
      <RouterLink to="/">返回首页</RouterLink>
      <button v-if="!privatePage" @click="share(true)">分享</button>
      <button v-if="!privatePage" @click="share(false)">复制链接</button>
      <button @click="top">回到顶部</button>
      <small role="status">{{ feedback }}</small>
    </aside>
    <article ref="article" class="article-grid">
      <header class="paper panel stack">
        <h1>{{ privatePage ? '私密 · ' : '' }}{{ post.title }}</h1>
        <small>
          {{ post.published_at && formatPostDate(post.published_at) }} · {{ post.views }} 次阅读 ·
          约 {{ minutes(post.body.replace(/\s/g, '').length) }} 分钟
        </small>
        <div class="controls" v-if="post.tags.length">
          <RouterLink v-for="tag in post.tags" :key="tag" :to="{ path: '/', query: { tag } }">#{{ tag }}</RouterLink>
        </div>
        <img v-if="post.cover" :src="privatePage ? post.cover.replace('/api/images/', '/api/admin/images/') : post.cover" alt="" style="width:100%" />
      </header>
      <MarkdownContent :source="post.body" show-contents />
      <footer v-if="links" class="paper panel stack">
        <RouterLink v-if="links.previous" :to="'/post/'+links.previous.id">上一篇 · {{ links.previous.title }}</RouterLink>
        <RouterLink v-if="links.next" :to="'/post/'+links.next.id">下一篇 · {{ links.next.title }}</RouterLink>
        <strong v-if="links.related?.length">相关文章</strong>
        <RouterLink v-for="item in links.related" :key="item.id" :to="'/post/'+item.id">{{ item.title }}</RouterLink>
      </footer>
    </article>
  </div>
  <ErrorPanel v-else-if="errorCode" :code="errorCode" :message="message" />
  <ElSkeleton v-else class="container" animated :rows="10" />
</template>
