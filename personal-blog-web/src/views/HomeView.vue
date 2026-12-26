<!-- 公开首页：展示已发布的文章，支持按标题和正文搜索、切换列表布局。 -->
<script setup lang="ts">
import { formatPostDate } from '../formatPostDate'
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ElInput } from 'element-plus/es/components/input/index'

type Post = {
  id: number
  title: string
  published_at: string | null
  body: string
  tags: string[]
}

const route = useRoute()
const activeTag = computed(() => typeof route.query.tag === 'string' ? route.query.tag : '')
const posts = ref<Post[]>([])
const isLoading = ref(true)
const errorMessage = ref('')
const query = ref('')
const listMode = ref(false)
const pageSize = 9
const currentPage = ref(1)

// 在浏览器里过滤公开内容，切换视图时无需重新请求数据。
const visiblePosts = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  return posts.value.filter(post =>
    (!activeTag.value || post.tags?.includes(activeTag.value)) &&
    (post.title.toLowerCase().includes(keyword) || post.body.toLowerCase().includes(keyword))
  )
})

// 先筛选，再取当前页的文章。
const totalPages = computed(() => Math.max(1, Math.ceil(visiblePosts.value.length / pageSize)))
const pagePosts = computed(() => {
  const start = (currentPage.value - 1) * pageSize
  return visiblePosts.value.slice(start, start + pageSize)
})

// 搜索条件改变时回到首页，列表缩短时保持页码有效。
watch([query, activeTag], () => { currentPage.value = 1 })
watch(totalPages, (pages) => { currentPage.value = Math.min(currentPage.value, pages) })

// 卡片只显示纯文字摘要。完整 Markdown 由文章详情页渲染。
function excerpt(body: string) {
  return body.replace(/!?(?:\[([^\]]*)\])\([^)]+\)/g, '$1')
    .replace(/^\s*(?:#{1,6}|[-*>])\s+/gm, '')
    .replace(/[`*~]/g, '')
    .replace(/\s+/g, ' ').trim().slice(0, 130)
}

// 加载公开文章，网络失败时允许在原页重试。
async function loadPosts() {
  isLoading.value = true
  errorMessage.value = ''
  try {
    const response = await fetch('/api/posts')
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    posts.value = await response.json()
  } catch (error) {
    errorMessage.value = '暂时无法加载文章。'
    console.error(error)
  } finally {
    isLoading.value = false
  }
}

onMounted(loadPosts)
</script>

<template>
  <section class="container archive" aria-labelledby="archive-heading">
    <div class="toolbar">
      <!-- 标题和结果数量放在一起，搜索与显示方式分组排列。 -->
      <div class="archive-heading">
        <h1 id="archive-heading">{{ query.trim() ? '搜索结果' : '全部文章' }}</h1>
        <span v-if="!isLoading && !errorMessage" class="count" aria-live="polite">{{ visiblePosts.length }} 篇</span>
      </div>
      <ElInput v-model="query" class="search-field" clearable
        aria-label="搜索文章" placeholder="搜索文章…" />
      <div class="switcher" role="group" aria-label="显示方式">
        <button type="button" :aria-pressed="!listMode" @click="listMode = false">
          卡片视图
        </button>
        <button type="button" :aria-pressed="listMode" @click="listMode = true">
          列表视图
        </button>
      </div>
    </div>
    <p v-if="activeTag">
      标签：{{ activeTag }}
      <RouterLink class="text-link" to="/">清除标签</RouterLink>
    </p>
    <p v-if="isLoading" role="status" class="notice">正在加载文章…</p>
    <p v-else-if="errorMessage" role="alert" class="notice">
      {{ errorMessage }} <button class="text-link" @click="loadPosts">重新加载</button>
    </p>
    <p v-else-if="!visiblePosts.length" class="notice">
      {{ query.trim() || activeTag ? '没有找到匹配的文章。' : '还没有发布文章。' }}
    </p>

    <!-- 两种视图共用同一份文章列表和详情链接。 -->
    <ul v-else class="post-grid" :class="{ 'list-mode': listMode }">
      <li v-for="post in pagePosts" :key="post.id">
        <article>
          <h2><RouterLink class="post-card" :to="`/post/${post.id}`">{{ post.title }}</RouterLink></h2>
          <small v-if="post.published_at">发布于 <time :datetime="post.published_at">{{ formatPostDate(post.published_at) }}</time></small>
          <!-- 点击标签后打开对应的文章列表。 -->
          <p v-if="post.tags?.length">
            <RouterLink v-for="tag in post.tags" :key="tag" class="text-link"
              :to="{ path: '/', query: { tag } }">#{{ tag }} </RouterLink>
          </p>
          <p class="post-summary">{{ excerpt(post.body) }}</p>
          <p class="post-length">{{ post.body.replace(/\s/g, '').length }} 字</p>
        </article>
      </li>
    </ul>
    <!-- 结果超过一页时显示翻页控件。 -->
    <nav v-if="!isLoading && !errorMessage && totalPages > 1" class="switcher" aria-label="文章分页">
      <button type="button" :disabled="currentPage === 1" @click="currentPage--">上一页</button>
      <span aria-live="polite">{{ currentPage }} / {{ totalPages }}</span>
      <button type="button" :disabled="currentPage === totalPages" @click="currentPage++">下一页</button>
    </nav>
  </section>
</template>
