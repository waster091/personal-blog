<!-- 公开归档：按北京时间的年月分组，保留没有发布日期的旧文章。 -->
<script setup lang="ts">
import { ElSkeleton } from 'element-plus/es/components/skeleton/index'
import { onMounted, ref } from 'vue'
import { api } from '../site'
type Entry = { id: number; title: string; published_at: string | null }
const groups = ref(new Map<string, Entry[]>())
const message = ref('加载中…')
const month = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'long', timeZone: 'Asia/Shanghai' })
const loading = ref(true)
const failed = ref(false)
async function load() {
  loading.value = true
  failed.value = false
  groups.value.clear()
  try {
    const entries = await api<Entry[]>('archive')
    for (const item of entries) {
      const label = item.published_at ? month.format(new Date(item.published_at)) : '早期文章'
      if (!groups.value.has(label)) groups.value.set(label, [])
      groups.value.get(label)?.push(item)
    }
    message.value = entries.length ? '' : '暂无已发布文章'
  } catch {
    failed.value = true
    message.value = '无法加载归档。'
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>
<template>
  <section class="container reading stack">
    <h1>文章归档</h1>
    <ElSkeleton v-if="loading" animated :rows="6" />
    <p v-else-if="message" role="status">{{ message }} <button v-if="failed" @click="load">重试</button></p>
    <section v-for="[label,posts] in groups" :key="label" class="paper panel stack">
      <strong>{{ label }} · {{ posts.length }} 篇</strong>
      <RouterLink v-for="post in posts" :key="post.id" :to="'/post/'+post.id">{{ post.title }}</RouterLink>
    </section>
  </section>
</template>
