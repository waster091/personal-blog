<!-- 公开首页：展示已发布的文章，支持按标题和正文搜索、切换列表布局。 -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ElInput } from 'element-plus/es/components/input/index'

type Post = {
  id: number
  title: string
  body: string
}

const posts = ref<Post[]>([])
const isLoading = ref(true)
const errorMessage = ref('')
const query = ref('')
const listMode = ref(false)

// 在浏览器里过滤公开内容，切换视图时无需重新请求数据。
const visiblePosts = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  return posts.value.filter(post =>
    post.title.toLowerCase().includes(keyword) || post.body.toLowerCase().includes(keyword)
  )
})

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
    <p v-if="isLoading" role="status" class="notice">正在加载文章…</p>
    <p v-else-if="errorMessage" role="alert" class="notice">
      {{ errorMessage }} <button class="text-link" @click="loadPosts">重新加载</button>
    </p>
    <p v-else-if="!visiblePosts.length" class="notice">
      {{ query.trim() ? '没有找到匹配的文章，试试其他关键词。' : '还没有发布文章。' }}
    </p>

    <!-- 两种视图共用同一份文章列表和详情链接。 -->
    <ul v-else class="post-grid" :class="{ 'list-mode': listMode }">
      <li v-for="post in visiblePosts" :key="post.id">
        <article>
          <h2><RouterLink class="post-card" :to="`/post/${post.id}`">{{ post.title }}</RouterLink></h2>
          <p class="post-summary">{{ excerpt(post.body) }}</p>
          <p class="post-length">{{ post.body.replace(/\s/g, '').length }} 字</p>
        </article>
      </li>
    </ul>
  </section>
</template>
