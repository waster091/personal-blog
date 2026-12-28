<!-- 私有备份记录：手动执行、跟踪执行结果、重试和下载校验后的 ZIP。 -->
<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../site'
import { downloadBackup } from '../downloadBackup'
import { notice } from '../interaction'
const states = { running: '执行中', success: '成功', failed: '失败', expired: '已清理' }
type Job = { id: string; state: keyof typeof states; started_at: string; finished_at: string | null; bytes: number; message: string }
const jobs = ref<Job[]>([])
const running = computed(() => jobs.value.some(job => job.state === 'running'))
const busy = ref(false)
const error = ref('')
let timer: number | undefined
let active = true
async function load() {
  clearTimeout(timer)
  busy.value = true
  error.value = ''
  try {
    jobs.value = await api<Job[]>('admin/backups')
    if (active && running.value) timer = window.setTimeout(load, 5000)
  } catch (e) {
    error.value = String(e)
  } finally {
    busy.value = false
  }
}
async function start() {
  if (running.value || busy.value) return
  busy.value = true
  try {
    await api('admin/backups', { method: 'POST' })
    notice.success('备份任务已启动')
  } catch (e) {
    notice.error(String(e))
  } finally {
    await load()
  }
}
async function download(id: string) {
  try {
    await downloadBackup(undefined, id)
  } catch (e) {
    notice.error(String(e))
  }
}
onMounted(load)
onBeforeUnmount(() => {
  active = false
  clearTimeout(timer)
})
</script>
<template>
  <section class="paper panel stack">
    <div class="controls">
      <h2>私有云备份</h2>
      <button :disabled="busy || running" @click="start">立即备份</button>
      <button :disabled="busy" @click="load">刷新记录</button>
    </div>
    <small>每周日北京时间 03:00 由独立任务触发，保留最近 3 份成功备份。</small>
    <p v-if="error" role="alert">{{ error }}</p>
    <details :open="running || jobs[0]?.state === 'failed'">
      <summary>备份记录 · {{ jobs.length ? states[jobs[0]!.state] : '暂无记录' }}</summary>
      <div class="controls" v-for="job in jobs" :key="job.id">
        <time>{{ new Date(job.started_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) }}</time>
        <strong>{{ states[job.state] }}</strong>
        <span v-if="job.bytes">{{ (job.bytes / 1048576).toFixed(2) }} MiB</span>
        {{ job.message }}
        <button v-if="job.state === 'success'" @click="download(job.id)">下载 ZIP</button>
        <button v-if="job.state === 'failed'" :disabled="busy || running" @click="start">重新备份</button>
      </div>
    </details>
  </section>
</template>
