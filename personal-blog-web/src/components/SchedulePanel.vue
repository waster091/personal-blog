<!-- 定时发布：预览已经预约的版本，区分仅改时间与替换内容。 -->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { api, send } from '../site'
import { confirmAction, notice } from '../interaction'
import type { EditableDraft } from '../draftEditing'
const props = defineProps<{ postId: number; version: number }>()
const emit = defineEmits<{ close: []; changed: [] }>()
const path = 'admin/posts/' + props.postId + '/schedule'
type Snapshot = Pick<EditableDraft, 'title' | 'body' | 'tags' | 'summary' | 'cover' | 'category_id'>
const saved = ref<{ due_at: string; snapshot: Snapshot } | null>()
const latest = ref<EditableDraft>()
const date = ref('')
const busy = ref(false)
const error = ref('')

// datetime-local 不携带时区，读写都明确使用北京时间。
function beijing(iso: string) {
  return new Date(Date.parse(iso) + 8 * 3600000).toISOString().slice(0, 16)
}
async function load() {
  error.value = ''
  try {
    const [job, post] = await Promise.all([
      api<typeof saved.value>(path), api<EditableDraft>('admin/posts/' + props.postId),
    ])
    if (post.edit_version !== props.version) {
      notice.warning('文章已修改，请根据刷新后的列表重新预约。')
      emit('changed')
      return
    }
    saved.value = job
    latest.value = post
    if (job) date.value = beijing(job.due_at)
  } catch (e) {
    error.value = String(e)
  }
}

async function change(action: 'cancel' | 'time' | 'replace') {
  if (busy.value) return
  if (action !== 'cancel' && !date.value) return notice.warning('请选择预约时间')
  const question = action === 'cancel' ? '确定取消预约？' : action === 'time'
    ? '保留原预约版本，仅调整发布时间？' : '按当前已保存的版本预约发布？'
  if (!await confirmAction(question)) return
  busy.value = true
  try {
    if (action === 'cancel') {
      await api(path + '?expected_version=' + props.version, { method: 'DELETE' })
    } else {
      await send(path, {
        expected_version: props.version, due_at: date.value + '+08:00', replace_content: action === 'replace',
      })
    }
    notice.success(action === 'cancel' ? '预约已取消' : '预约已保存')
    emit('changed')
  } catch (e) {
    notice.error(String(e))
  } finally {
    busy.value = false
  }
}
onMounted(load)
</script>
<template>
  <section class="paper panel stack">
    <div class="controls">
      <h2>定时发布</h2><button :disabled="busy" @click="emit('close')">关闭</button>
    </div>
    <p v-if="error">{{ error }} <button @click="load">重试</button></p>
    <template v-else-if="latest">
      <details v-if="saved">
        <summary>已预约版本 · {{ beijing(saved.due_at).replace('T', ' ') }} · {{ saved.snapshot.title }}</summary>
        <p>{{ saved.snapshot.summary }} {{ saved.snapshot.tags.join(' · ') }} {{ saved.snapshot.cover }}</p>
        <pre>{{ saved.snapshot.body }}</pre>
      </details>
      <details>
        <summary>当前已保存版本 · {{ latest.title }}</summary>
        <p>{{ latest.summary }} {{ latest.tags.join(' · ') }} {{ latest.cover }}</p>
        <pre>{{ latest.body }}</pre>
      </details>
      <div class="controls">
        <label>北京时间 <input type="datetime-local" v-model="date" /></label>
        <button v-if="saved" :disabled="busy" @click="change('time')">仅修改时间</button>
        <button :disabled="busy" @click="change('replace')">{{ saved ? '更新预约内容和时间' : '确认预约' }}</button>
        <button v-if="saved" :disabled="busy" @click="change('cancel')">取消预约</button>
      </div>
    </template>
    <span v-else>读取中…</span>
  </section>
</template>
<style scoped>
pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 30vh; overflow: auto }
</style>
