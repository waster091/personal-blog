<!-- 公开首页：展示已发布的文章，支持按标题和正文搜索、切换列表布局。 -->
<script setup lang="ts">
import { formatPostDate } from '../formatPostDate'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ElInput } from 'element-plus/es/components/input/index'

import { site, minutes } from '../site'
import ProfileCard from '../components/ProfileCard.vue'

type Post = {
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
const activeTag = computed(() => typeof route.query.tag === 'string' ? route.query.tag : '')
const posts = ref<Post[]>([])
const isLoading = ref(true)
const errorMessage = ref('')
const query = ref('')
const listMode = ref(true)
const sort = ref('latest')
const hasSidebar = computed(() => site.value?.show_profile || site.value?.show_tags)
const total = ref(0)
const pageSize = ref(9)
const currentPage = ref(1)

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
  try {
    const response = await fetch(`/api/posts?${params}`, { signal: request.signal })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const result: { items: Post[]; total: number; page: number; page_size: number } = await response.json()
    if (request.signal.aborted) return

    posts.value = result.items
    total.value = result.total
    pageSize.value = result.page_size
    currentPage.value = result.page
  } catch (error) {
    if (request.signal.aborted) return
    errorMessage.value = '暂时无法加载文章。'
    console.error(error)
  } finally {
    if (!request.signal.aborted) isLoading.value = false
  }
}

// 搜索内容或标签变化后，从第一页重新查询。
watch([query, activeTag, sort], () => { void loadPosts(1) }, { immediate: true })
onBeforeUnmount(() => pendingRequest?.abort())
</script>

<template>
  <section class="container archive" aria-labelledby="archive-heading">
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
          <div class="switcher">
            <button :aria-pressed="sort === 'latest'" @click="sort = 'latest'">最新文章</button>
            <button :aria-pressed="sort === 'popular'" @click="sort = 'popular'">热门文章 · 近 30 天</button>
          </div>
        </div>
        <p v-if="activeTag">
          标签：{{ activeTag }}
          <RouterLink class="text-link" to="/">清除标签</RouterLink>
        </p>
        <p v-if="isLoading" role="status" class="notice">正在加载文章…</p>
        <p v-else-if="errorMessage" role="alert" class="notice">
          {{ errorMessage }} <button class="text-link" @click="loadPosts(currentPage)">重新加载</button>
        </p>
        <p v-else-if="!posts.length" class="notice">
          {{ query.trim() || activeTag ? '没有找到匹配的文章。' : '还没有发布文章。' }}
        </p>

        <!-- 两种视图共用同一份文章列表和详情链接。 -->
        <ul v-else class="post-grid" :class="{ 'list-mode': listMode }">
          <li v-for="post in posts" :key="post.id">
            <article>
              <RouterLink v-if="post.cover" class="post-cover" :to="'/post/'+post.id">
                <img :src="post.cover" :alt="post.title" loading="lazy" />
              </RouterLink>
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
