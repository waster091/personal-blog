<!-- 查看保存历史、与当前输入并排对比，从历史记录恢复到编辑器。 -->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { api } from '../site'
import type { EditableDraft } from '../draftEditing'
import { confirmAction, notice } from '../interaction'
import { formatPostDate } from '../formatPostDate'

type RecordItem = { id: number; kind: string; created_at: string; snapshot: EditableDraft }
const props = defineProps<{
  current: EditableDraft
  disabled: boolean
  categories: { id: number; name: string }[]
}>()
const emit = defineEmits<{ restore: [id: number] }>()
const items = ref<RecordItem[]>([])
const selected = ref<RecordItem>()
const opened = ref(false)
const loading = ref(false)
const versions = computed(() => selected.value ? [selected.value.snapshot, props.current] : [])

async function open() {
  loading.value = true
  try {
    items.value = await api<RecordItem[]>('admin/posts/' + props.current.id + '/history')
    selected.value = items.value[0]
    opened.value = true
  } catch (error) {
    notice.error(String(error))
  } finally {
    loading.value = false
  }
}

async function recover() {
  const item = selected.value
  if (!item || props.disabled) return
  if (!await confirmAction('将该版本恢复为草稿或待发布修改？当前输入会先保存，公开内容仍由你手动发布。')) return
  opened.value = false
  emit('restore', item.id)
}
</script>
<template>
  <button type="button" :disabled="disabled || loading" @click="open">历史版本</button>
  <div class="paper panel history stack" v-if="opened">
    <div class="controls">
      <select v-model="selected" aria-label="版本时间">
        <option v-for="item in items" :key="item.id" :value="item">{{ formatPostDate(item.created_at) }} · {{ item.kind }} #{{ item.id }}</option>
      </select>
      <button :disabled="disabled || !selected" @click="recover">恢复此版本</button>
      <button @click="opened = false">关闭</button>
    </div>
    <p v-if="!selected">暂无已保存版本。</p>
    <div class="compare">
      <section v-for="(version, index) in versions" :key="index" class="stack">
        <strong>{{ index === 0 ? '历史版本' : '当前输入' }}</strong>
        <div>{{ version.title }} · {{ categories.find(c => c.id === version.category_id)?.name || '未分类' }}</div>
        <p>{{ version.summary }}　{{ version.tags.join('、') }}</p>
        <img v-if="version.cover" :src="version.cover.replace('/api/images/', '/api/admin/images/')" width="120" alt="封面" />
        <pre>{{ version.body }}</pre>
      </section>
    </div>
  </div>
</template>
<style scoped>
.history { position: fixed; inset: 10vh 8vw; overflow: auto; z-index: 28; box-shadow: 0 0 0 100vmax #20293750 }
.compare { display: grid; grid-template-columns: 1fr 1fr; gap: 26px }
pre { white-space: pre-wrap; overflow-wrap: anywhere }
</style>
