<!-- 后台控制台：按北京时间查看阅读趋势、热门文章、分类及资源用量。 -->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElSkeleton } from 'element-plus/es/components/skeleton/index'
import { api } from '../site'
import { formatPostDate } from '../formatPostDate'

type Dashboard = {
  articles: number
  drafts: number
  private_count: number
  scheduled: number
  views: number
  trend: { day: string; views: number }[]
  latest: { id: number; title: string; published_at: string | null }[]
  popular: { id: number; title: string; views: number }[]
  categories: { name: string; total: number }[]
  storage: { total: number; bytes: number; unknown: number }
  ai: { calls: number; successes: number; inputs: number | null; outputs: number | null; unknown: number }
}
const data = ref<Dashboard>()
const days = ref(7)
const message = ref('')
const point = ref<number>()
const peak = computed(() => Math.max(1, ...(data.value?.trend.map(row => row.views) ?? [])))
const points = computed(() => data.value?.trend.map((row, index, all) => ({
  ...row, x: 8 + index * 784 / (all.length - 1), y: 162 - row.views * 150 / peak.value,
})) ?? [])
const current = computed(() => points.value[point.value ?? points.value.length - 1])
const line = computed(() => points.value.map(p => p.x + ',' + p.y).join(' '))

// 快速切换日期时仅使用最后一次请求的结果。
let sequence = 0
async function load() {
  const request = ++sequence
  data.value = undefined
  point.value = undefined
  message.value = ''
  try {
    const result = await api<Dashboard>('admin/dashboard?days=' + days.value)
    if (request === sequence) data.value = result
  } catch (e) {
    if (request === sequence) message.value = String(e)
  }
}
watch(days, load, { immediate: true })
</script>
<template>
  <section class="stack">
    <div class="workspace-bar">
      <h1>控制台</h1>
      <div class="switcher">
        <button v-for="n in [7,30,90]" :key="n" :aria-pressed="n === days" @click="days = n">近 {{ n }} 天</button>
      </div>
    </div>
    <p v-if="message" role="alert">{{ message }} <button @click="load">重试</button></p>
    <ElSkeleton v-else-if="!data" animated :rows="10" />
    <template v-else>
      <div class="metrics">
        <RouterLink class="paper panel" to="/admin/posts">文章总数 {{ data.articles }}</RouterLink>
        <div class="paper panel">草稿 {{ data.drafts }}</div>
        <div class="paper panel">累计阅读 {{ data.views }}</div>
        <div class="paper panel">私密 {{ data.private_count }}</div>
        <div class="paper panel">已预约 {{ data.scheduled }}</div>
        <RouterLink class="paper panel" to="/admin/images">
          图片 {{ data.storage.total }} 张 · {{ (data.storage.bytes / 1048576).toFixed(2) }} MiB
          <small v-if="data.storage.unknown">另有 {{ data.storage.unknown }} 张大小未知</small>
        </RouterLink>
      </div>
      <section class="paper panel">
        <div class="workspace-bar">
          <h2>近 {{ days }} 天阅读趋势</h2>
          <span v-if="current">{{ current.day }} · {{ current.views }} 次</span>
        </div>
        <svg viewBox="0 0 800 174" aria-label="每日阅读量" @mouseleave="point = undefined">
          <path d="M8 162H792" stroke="var(--border)" />
          <polyline :points="line" fill="none" stroke="var(--accent)" stroke-width="2" />
          <circle v-if="current" :cx="current.x" :cy="current.y" r="4" fill="var(--accent)" />
          <rect v-for="(p,i) in points" :key="p.day" :x="p.x - 392/(days-1)" :width="784/(days-1)"
            height="174" fill="transparent" @mouseenter="point = i"><title>{{ p.day }} · {{ p.views }}</title></rect>
        </svg>
        <div class="workspace-bar"><small>{{ points[0]?.day }}</small><small>{{ points.at(-1)?.day }}</small></div>
      </section>
      <div class="columns">
        <section class="paper panel stack">
          <h2>近 {{ days }} 天热门文章</h2>
          <span v-if="!data.popular.length">暂无阅读记录</span>
          <RouterLink v-for="(post,i) in data.popular" :key="post.id" :to="'/post/'+post.id">
            {{ i+1 }}. {{ post.title }} · {{ post.views }} 次
          </RouterLink>
        </section>
        <section class="paper panel stack">
          <h2>分类分布</h2>
          <div v-for="(item,i) in data.categories" :key="i" class="controls">
            <meter min="0" :max="data.articles" :value="item.total"></meter>{{ item.name }} · {{ item.total }} 篇
          </div>
        </section>
        <section class="paper panel stack">
          <h2>近 {{ days }} 天 AI 用量</h2>
          <span>调用 {{ data.ai.calls }} 次 · 成功率 {{ data.ai.calls ? (100 * data.ai.successes / data.ai.calls).toFixed(1) + '%' : '—' }}</span>
          <span>已知输入 Token {{ data.ai.inputs ?? (data.ai.calls ? '未知' : 0) }}</span>
          <span>已知输出 Token {{ data.ai.outputs ?? (data.ai.calls ? '未知' : 0) }}</span>
          <small v-if="data.ai.unknown">{{ data.ai.unknown }} 次调用存在未知用量</small>
        </section>
        <section class="paper panel stack">
          <h2>最近发布</h2>
          <span v-if="!data.latest.length">暂无已发布文章</span>
          <RouterLink v-for="post in data.latest" :key="post.id" :to="'/post/'+post.id">
            {{ post.title }}　{{ post.published_at && formatPostDate(post.published_at) }}
          </RouterLink>
        </section>
      </div>
    </template>
  </section>
</template>
<style scoped>
.metrics, .columns { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 16px }
.columns { grid-template-columns: repeat(2,minmax(0,1fr)); overflow-wrap: anywhere }
svg { display: block; width: 100% }
</style>
