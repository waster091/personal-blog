<!-- AI 侧栏：先展示建议，只有点击采用后才修改本地表单。 -->
<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { send } from '../site'
import { parsePostTags } from '../postTags'

const title = defineModel<string>('title', { required: true })
const summary = defineModel<string>('summary', { required: true })
const tags = defineModel<string>('tags', { required: true })
const body = defineModel<string>('body', { required: true })
const props = defineProps<{ start: number; end: number }>()
const drawer = ref<HTMLDialogElement>()
const actions = {
  title: '生成标题', summary: '生成摘要', tags: '推荐标签',
  polish: '润色正文', continue: '续写文章', correct: '检查错别字',
}
type Action = keyof typeof actions
type Suggestions = { title: string; summary: string; tags: string[] }
const action = ref<Action>('title')
const busy = ref(false)
const message = ref('')
const result = ref('')
const original = ref('')
const selected = ref('')
const from = ref(0)
const to = ref(0)
const changed = computed(() => original.value !== body.value)
let sequence = 0

function open() {
  from.value = props.start
  to.value = props.end
  original.value = body.value
  selected.value = body.value.slice(from.value, to.value)
  result.value = ''
  message.value = ''
  drawer.value?.showModal()
}
defineExpose({ open })

// 关闭抽屉后忽略旧请求，防止迟到的结果跑到下一次预览。
function cancel() {
  sequence++
  busy.value = false
}
onUnmounted(cancel)

async function generate(kind: Action) {
  if (busy.value) return
  const text = (kind === 'polish' || kind === 'correct') && selected.value ? selected.value : body.value
  if (!text.trim() || Array.from(text).length > 30000) {
    message.value = '请输入 1 至 30,000 个字符，长文可选中一段润色或纠错。'
    return
  }
  const request = ++sequence
  busy.value = true
  action.value = kind
  result.value = ''
  message.value = ''
  try {
    let output: string
    if (kind === 'title' || kind === 'summary' || kind === 'tags') {
      const suggestions = await send<Suggestions>('admin/writing-suggestions', { body: text }, 'POST')
      output = kind === 'tags' ? suggestions.tags.join(', ') : suggestions[kind]
    } else {
      const edit = await send<{ text: string }>('admin/writing-edit', { body: text, action: kind }, 'POST')
      output = edit.text
    }
    if (request !== sequence) return
    result.value = output
    if (!output.trim()) message.value = '没有可采用的建议。'
  } catch (error) {
    if (request === sequence) message.value = String(error)
  } finally {
    if (request === sequence) busy.value = false
  }
}

// 只替换生成时选中的范围，续写固定追加到文末。
function apply() {
  if (busy.value || changed.value || !result.value.trim()) return
  const value = result.value
  switch (action.value) {
    case 'title': title.value = value.slice(0, 200); break
    case 'summary': summary.value = value.slice(0, 500); break
    case 'tags': tags.value = parsePostTags(tags.value + ',' + value).join(', '); break
    case 'continue': body.value += '\n\n' + value; break
    default:
      body.value = selected.value
        ? body.value.slice(0, from.value) + value + body.value.slice(to.value)
        : value
  }
  drawer.value?.close()
}
</script>

<template>
  <dialog ref="drawer" class="assistant panel" @close="cancel">
    <div class="stack">
      <div class="workspace-bar"><h2>AI 写作助手</h2><button type="button" @click="drawer?.close()">关闭</button></div>
      <p>点击功能后将内容发送给 DeepSeek。{{ selected ? '润色和纠错仅发送选中部分，其余功能发送全文。' : '本次处理全文。' }}</p>
      <div class="controls">
        <button type="button" v-for="(label,key) in actions" :key="key" :disabled="busy || changed"
          @click="generate(key)">{{ label }}</button>
      </div>
      <p v-if="changed" role="alert">正文已变化，请关闭后重新生成。</p>
      <p v-else-if="message || busy" role="status">{{ busy ? '生成中…' : message }}</p>
      <template v-if="result && !changed">
        <details v-if="action === 'polish' || action === 'correct'">
          <summary>核对原文</summary>
          <div style="white-space:pre-wrap">{{ selected || original }}</div>
        </details>
        <strong>{{ actions[action] }} · 预览</strong>
        <div style="white-space:pre-wrap">{{ result }}</div>
        <button type="button" @click="apply">{{ action === 'continue' ? '追加至文末' : '采用建议' }}</button>
      </template>
    </div>
  </dialog>
</template>
<style scoped>
.assistant {
  margin: 0 0 0 auto;
  width: 460px;
  max-height: 100vh;
  height: 100vh;
  border: 1px solid var(--border);
  color: inherit;
}
</style>
