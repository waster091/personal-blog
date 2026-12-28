<!-- 公开首页：展示已发布的文章，支持按标题和正文搜索、切换列表布局。 -->
<script setup lang="ts">
import { formatPostDate } from '../formatPostDate'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, onBeforeRouteLeave } from 'vue-router'
import { ElSkeleton } from 'element-plus/es/components/skeleton/index'
import { ElInput } from 'element-plus/es/components/input/index'

import { site, minutes, siteError, refreshSite } from '../site'
import ProfileCard from '../components/ProfileCard.vue'

type Post = {
  category_name: string | null
  pinned: boolean
  cover: string
  views: number
  recent: number
  id: number
  title: string
  published_at: string | null
  summary: string
  character_count: number
  tags: string[]
}

const route = useRoute()
// 从详情返回时恢复本标签页的浏览状态，明确点击新标签时优先使用新筛选。
type Position = { q: string; tag: string; category: string; sort: string; page: number; list: boolean; y: number }
function lastPosition(): Position | undefined {
  try {
    const value = sessionStorage.getItem('blog-home')
    if (!value || route.hash) return
    const saved: Position = JSON.parse(value)
    if (!route.query.tag || route.query.tag === saved.tag) return saved
  } catch { /* 浏览器禁用存储时使用默认筛选。 */ }
}
const saved = lastPosition()
const activeTag = ref(String(route.query.tag ?? saved?.tag ?? ''))
const category = ref(saved?.category ?? '')
let restoreY = saved?.y
const posts = ref<Post[]>([])
const isLoading = ref(true)
const errorMessage = ref('')
const query = ref(saved?.q ?? '')
const listMode = ref(saved?.list ?? true)
const sort = ref(saved?.sort ?? 'latest')
const hasSidebar = computed(() => site.value?.show_profile || site.value?.show_tags)
const total = ref(0)
const pageSize = ref(9)
const currentPage = ref(saved?.page ?? 1)

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))
let pendingRequest: AbortController | undefined

// 后端先筛选再分页，取消旧请求避免搜索结果被迟到的响应覆盖。
async function loadPosts(page: number) {
  pendingRequest?.abort()
  const request = new AbortController()
  pendingRequest = request
  isLoading.value = true
  errorMessage.value = ''

  const params = new URLSearchParams({ page: String(page), q: query.value.trim(), tag: activeTag.value, sort: sort.value })
  if (category.value) params.set("category", category.value)
  try {
    const response = await fetch(`/api/posts?${params}`, { signal: request.signal })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const result: { items: Post[]; total: number; page: number; page_size: number } = await response.json()
    if (request.signal.aborted) return

    posts.value = result.items
    total.value = result.total
    pageSize.value = result.page_size
    currentPage.value = result.page
    if (restoreY !== undefined) {
      const y = restoreY
      restoreY = undefined
      await nextTick()
      requestAnimationFrame(() => {
        if (!request.signal.aborted) window.scrollTo({ top: y, behavior: 'instant' })
      })
    }
  } catch (error) {
    if (request.signal.aborted) return
    errorMessage.value = '暂时无法加载文章。'
    console.error(error)
  } finally {
    if (!request.signal.aborted) isLoading.value = false
  }
}

// 输入间隔不足 300 毫秒时合并查询，切换筛选则立即生效。
let timer: number | undefined
watch(query, () => {
  clearTimeout(timer)
  pendingRequest?.abort()
  timer = window.setTimeout(() => loadPosts(1), 300)
})
watch(() => route.query.tag, tag => {
  if (route.path === '/') activeTag.value = String(tag ?? '')
})
watch([activeTag, category, sort], () => {
  clearTimeout(timer)
  void loadPosts(1)
})
onBeforeRouteLeave(() => {
  try {
    sessionStorage.setItem('blog-home', JSON.stringify({
      q: query.value, tag: activeTag.value, category: category.value, sort: sort.value,
      page: currentPage.value, list: listMode.value, y: window.scrollY,
    }))
  } catch { /* 存储不可用时仍可打开文章。 */ }
})
onBeforeUnmount(() => {
  clearTimeout(timer)
  pendingRequest?.abort()
})
void loadPosts(currentPage.value)
</script>

<template>
  <section class="container archive" aria-labelledby="archive-heading">
    <p v-if="siteError" role="alert">{{ siteError }} <button @click="refreshSite">重新加载</button></p>
    <div v-if="site?.show_banner && (site.background || site.signature)" class="blog-banner paper">
      <img v-if="site.background" :src="site.background" alt="" />
      <div v-if="site.signature" class="panel">{{ site.signature }}</div>
    </div>
    <div :class="{ 'home-grid': hasSidebar }">
      <div>
        <div class="toolbar">
          <!-- 标题和结果数量放在一起，搜索与显示方式分组排列。 -->
          <div class="archive-heading">
            <h1 id="archive-heading">{{ query.trim() ? '搜索结果' : '全部文章' }}</h1>
            <span v-if="!isLoading && !errorMessage" class="count" aria-live="polite">{{ total }} 篇</span>
          </div>
          <ElInput id="search" v-model="query" class="search-field" clearable
            aria-label="搜索文章" maxlength="200" placeholder="搜索文章…" />
          <div class="switcher" role="group" aria-label="显示方式">
            <button type="button" :aria-pressed="!listMode" @click="listMode = false">
              卡片视图
            </button>
            <button type="button" :aria-pressed="listMode" @click="listMode = true">
              列表视图
            </button>
          </div>
        </div>
        <div class="toolbar">
          <select v-model="category" aria-label="按文章分类筛选">
            <option value="">全部分类</option>
            <option v-if="category && !site?.categories.some(c => String(c.id) === category)" :value="category">先前选择的分类</option>
            <option v-for="item in site?.categories" :key="item.id" :value="String(item.id)">{{ item.name }}</option>
          </select>
          <div class="switcher">
            <button :aria-pressed="sort === 'latest'" @click="sort = 'latest'">最新文章</button>
            <button :aria-pressed="sort === 'popular'" @click="sort = 'popular'">热门文章 · 近 30 天</button>
          </div>
        </div>
        <p v-if="activeTag">
          标签：{{ activeTag }}
          <RouterLink class="text-link" to="/" @click="activeTag = ''">清除标签</RouterLink>
        </p>
        <ElSkeleton v-if="isLoading" animated :rows="8" />
        <p v-else-if="errorMessage" role="alert" class="notice">
          {{ errorMessage }} <button class="text-link" @click="loadPosts(currentPage)">重新加载</button>
        </p>
        <p v-else-if="!posts.length" class="notice">
          {{ query.trim() || activeTag || category ? '没有找到匹配的文章。' : '还没有发布文章。' }}
        </p>

        <!-- 两种视图共用同一份文章列表和详情链接。 -->
        <ul v-else class="post-grid" :class="{ 'list-mode': listMode }">
          <li v-for="post in posts" :key="post.id">
            <article>
              <RouterLink v-if="post.cover" class="post-cover" :to="'/post/'+post.id">
                <img :src="post.cover" :alt="post.title" loading="lazy" />
              </RouterLink>
              <div v-if="post.pinned || post.category_name">
                <span v-if="post.pinned" class="state">置顶</span>
                <small>{{ post.category_name }}</small>
              </div>
              <h2><RouterLink class="post-card" :to="`/post/${post.id}`">{{ post.title }}</RouterLink></h2>
              <small v-if="post.published_at">发布于 <time :datetime="post.published_at">{{ formatPostDate(post.published_at) }}</time></small>
              <!-- 点击标签后打开对应的文章列表。 -->
              <p v-if="post.tags?.length">
                <RouterLink v-for="tag in post.tags" :key="tag" class="text-link"
                  :to="{ path: '/', query: { tag } }">#{{ tag }} </RouterLink>
              </p>
              <p class="post-summary">{{ post.summary }}</p>
              <p class="post-length">{{ post.character_count }} 字 · 约 {{ minutes(post.character_count) }} 分钟 · {{ post.views }} 次阅读
                <span v-if="sort === 'popular'"> · 近 30 天 {{ post.recent }} 次</span></p>
            </article>
          </li>
        </ul>
        <!-- 结果超过一页时显示翻页控件。 -->
        <nav v-if="!isLoading && !errorMessage && totalPages > 1" class="switcher" aria-label="文章分页">
          <button type="button" :disabled="currentPage === 1" @click="loadPosts(currentPage - 1)">上一页</button>
          <span aria-live="polite">{{ currentPage }} / {{ totalPages }}</span>
          <button type="button" :disabled="currentPage === totalPages" @click="loadPosts(currentPage + 1)">下一页</button>
        </nav>
      </div>
      <aside v-if="hasSidebar" class="stack">
        <ProfileCard v-if="site?.show_profile" />
        <section v-if="site?.show_tags && site.tags.length" class="paper panel stack">
          <strong>热门标签</strong>
          <RouterLink v-for="item in site.tags.slice(0, 12)" :key="item.tag"
            :to="{ path: '/', query: { tag: item.tag } }">{{ item.tag }} · {{ item.total }}</RouterLink>
        </section>
      </aside>
    </div>
  </section>
</template>
