<!-- 后台控制台：查看文章数量、两周阅读变化和最近发布的文章。 -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '../site'
import { formatPostDate } from '../formatPostDate'

type Dashboard = {
  articles: number
  drafts: number
  views: number
  trend: { day: string; views: number }[]
  latest: { id: number; title: string; published_at: string | null }[]
}

const data = ref<Dashboard>()
const message = ref('正在读取统计…')
const max = computed(() => Math.max(1, ...(data.value?.trend.map(row => row.views) ?? [])))
onMounted(async () => {
  try {
    data.value = await api<Dashboard>('admin/dashboard')
  } catch (error) {
    message.value = String(error)
  }
})
</script>

<template>
  <section class="stack">
    <h1>控制台</h1>
    <template v-if="data">
      <div class="metrics">
        <RouterLink class="paper panel" to="/admin/posts">文章总数 {{ data.articles }}</RouterLink>
        <div class="paper panel">草稿 {{ data.drafts }}</div>
        <div class="paper panel">累计阅读 {{ data.views }}</div>
      </div>
      <section class="paper panel">
        <h2>近 14 天阅读趋势</h2>
        <div class="trend">
          <div v-for="item in data.trend" :key="item.day">
            {{ item.views }}
            <div :style="{ height: (item.views / max * 130) + 'px' }"></div>
            <small>{{ item.day.slice(5) }}</small>
          </div>
        </div>
      </section>
      <section class="paper panel stack">
        <h2>最近发布</h2>
        <span v-if="!data.latest.length">暂无已发布文章</span>
        <RouterLink v-for="post in data.latest" :key="post.id" :to="'/post/'+post.id">
          {{ post.title }}　{{ post.published_at && formatPostDate(post.published_at) }}
        </RouterLink>
      </section>
    </template>
    <p v-else role="status">{{ message }}</p>
  </section>
</template>
<style scoped>
.metrics { display: grid; grid-template-columns: repeat(3,1fr); gap: 16px }
.trend { display: flex; align-items: end; justify-content: space-around; text-align: center }
.trend div div { width: 22px; background: var(--accent); margin: 6px auto }
</style>
