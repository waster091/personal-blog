<!-- 共用编辑器：管理写作工具、光标选区、配图、实时预览和发布按钮。 -->
<script setup lang="ts">
import VersionPanel from './VersionPanel.vue'
import { parsePostTags } from '../postTags'
import { notice } from '../interaction'
import { api } from '../site'
import { computed, nextTick, ref, watch, onMounted, onUnmounted } from 'vue'
import { ElButton } from 'element-plus/es/components/button/index'
import { minutes, preview, upload } from '../site'
import type { EditableDraft } from '../draftEditing'
import MarkdownContent from './MarkdownContent.vue'
import WritingAssistant from './WritingAssistant.vue'
import ImagePicker from './ImagePicker.vue'

const props = defineProps<{
  saved?: EditableDraft
  dirty: boolean
  busy: boolean
  saving: boolean
  conflict: boolean
  message: string
}>()
const emit = defineEmits<{ action: [kind: 'save' | 'publish' | 'discard' | 'restore', restoreId?: number]; changed: [] }>()
const category = defineModel<number | null>('category', { required: true })
const categories = ref<{ id: number; name: string }[]>([])
const title = defineModel<string>('title', { required: true })
const body = defineModel<string>('body', { required: true })
const tags = defineModel<string>('tags', { required: true })
const cover = defineModel<string>('cover', { required: true })
const summary = defineModel<string>('summary', { required: true })
const uploading = defineModel<boolean>('uploading', { required: true })
const published = computed(() => props.saved?.status === 'published')
const locked = computed(() => props.conflict || props.busy || props.saving || uploading.value)
const count = computed(() => Array.from(body.value.replace(/\s/g, '')).length)
const mode = ref<'edit' | 'split' | 'preview'>('split')
const full = ref(false)
const input = ref<HTMLTextAreaElement>()
const file = ref<HTMLInputElement>()
const ai = ref<InstanceType<typeof WritingAssistant>>()
const error = ref('')
const start = ref(0)
const end = ref(0)
const tools = [
  ['加粗', '**', '**'], ['斜体', '*', '*'], ['标题', '## ', ''],
  ['引用', '> ', ''], ['代码', '```\n', '\n```'], ['链接', '[', '](https://)'],
] as const
const previewBody = computed(() => body.value.replace(
  /(!\[[^\]]*\]\()\/api\/images\/([a-f0-9-]+\.(?:png|jpg|webp))\)/g,
  '$1/api/admin/images/$2)',
))
// 发生冲突时退出全屏，方便查看服务器版和自己的输入。
watch(() => props.conflict, (conflict) => {
  if (conflict) full.value = false
})
watch([title, body, tags, summary, cover, category], () => {
  if (!props.busy) {
    error.value = ''
    emit('changed')
  }
})

// 保留文本框失焦前的位置，打开图库或 AI 面板后仍能操作原来的选区。
function remember() {
  if (!input.value || uploading.value) return
  start.value = input.value.selectionStart
  end.value = input.value.selectionEnd
}
async function insert(before: string, after: string, replace = false) {
  const position = Math.min(start.value, body.value.length)
  const selection = replace ? '' : body.value.slice(position, end.value)
  const text = before + selection + after
  body.value = body.value.slice(0, position) + text + body.value.slice(end.value)
  if (mode.value === 'preview') mode.value = 'split'
  await nextTick()
  input.value?.focus()
  const cursor = position + before.length
  input.value?.setSelectionRange(cursor, cursor + selection.length)
  remember()
}
function insertImage(url: string) {
  void insert('![文章配图](' + url + ')', '', true)
}

async function uploadBody(event: Event) {
  const el = event.target as HTMLInputElement
  const selected = el.files?.[0]
  el.value = ''
  if (!selected || uploading.value) return
  uploading.value = true
  error.value = ''
  try {
    const url = await upload(selected)
    insertImage(url)
  } catch (reason) {
    error.value = String(reason)
  } finally {
    uploading.value = false
  }
}
// 只在正文中处理格式快捷键。保存快捷键适用于整张表单。
function shortcuts(event: KeyboardEvent) {
  if (!(event.ctrlKey || event.metaKey) || event.isComposing || event.altKey ||
      document.querySelector('dialog[open], .el-message-box, .history')) return
  const key = event.key.toLowerCase()
  if (key === 's') {
    event.preventDefault()
    if (!locked.value) emit('action', 'save')
  } else if ((key === 'b' || key === 'i') && event.target === input.value) {
    event.preventDefault()
    remember()
    const marker = key === 'b' ? '**' : '*'
    void insert(marker, marker)
  }
}
onMounted(() => {
  window.addEventListener('keydown', shortcuts)
  void api<typeof categories.value>('admin/categories').then(data => { categories.value = data })
    .catch(error => notice.error(String(error)))
})
onUnmounted(() => window.removeEventListener('keydown', shortcuts))
</script>

<template>
  <section :class="{ 'full-editor': full }" @keydown.esc="full = false">
    <div class="controls editor-top">
      <RouterLink to="/admin/posts">返回</RouterLink>
      <strong>{{ published ? '编辑文章' : saved ? '编辑草稿' : '写文章' }}</strong>
      <span role="status">{{ uploading ? '上传中…' : saving ? '保存中…' : busy ? '处理中…' : dirty && !title.trim() ? '填写标题后自动保存' : dirty ? '未保存' : saved ? '已保存' : '' }}</span>
      <RouterLink v-if="published && saved" :to="(saved.private ? '/admin/read/' : '/post/')+saved.id">查看文章</RouterLink>
      <button v-if="saved?.has_revision" type="button" :disabled="locked" @click="emit('action','discard')">丢弃待发布修改</button>
      <VersionPanel v-if="saved" :disabled="locked" :categories="categories"
        :current="{ ...saved, title, body, cover, summary, category_id: category, tags: parsePostTags(tags) }"
        @restore="emit('action','restore',$event)" />
      <ElButton :disabled="busy || uploading" @click="ai?.open()">AI 写作助手</ElButton>
      <ElButton :disabled="locked || !title.trim()" @click="emit('action','save')">
        {{ published ? '保存修改稿' : '保存草稿' }}
      </ElButton>
      <ElButton type="primary" :disabled="locked || (published && !dirty && !saved?.has_revision)" @click="emit('action','publish')">
        {{ saved?.private ? '保存为私密文章' : published ? '发布更新' : '发布' }}
      </ElButton>
      <button type="button" @click="full = !full">{{ full ? '退出全屏' : '全屏' }}</button>
    </div>
    <p v-if="saved?.due_at">已预约 {{ new Date(saved.due_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}) }}（北京时间），继续编辑会保留为待发布修改。</p>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <fieldset class="editor paper" :disabled="busy || uploading">
      <input class="editor-title" v-model="title" placeholder="输入文章标题" aria-label="标题" maxlength="200" />
      <div class="metadata">
        <input v-model="summary" placeholder="文章摘要，留空时自动截取正文" maxlength="500" aria-label="文章摘要" />
        <select v-model="category" aria-label="文章分类">
          <option :value="null">未分类</option>
          <option v-for="item in categories" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
        <input v-model="tags" placeholder="标签，用逗号分隔" aria-label="标签" />
        <img v-if="cover" :src="preview(cover)" alt="封面" height="42" />
        <ImagePicker @select="cover = $event">{{ cover ? '更换封面' : '添加封面' }}</ImagePicker>
        <button v-if="cover" type="button" @click="cover = ''">移除</button>
      </div>
      <div class="controls formatting">
        <button v-for="[label,before,after] in tools" :key="label" type="button"
          @click="insert(before, after)">{{ label }}</button>
        <input hidden ref="file" type="file" accept="image/png,image/jpeg,image/webp" @change="uploadBody" />
        <button type="button" @click="file?.click()">上传图片</button>
        <ImagePicker @select="insertImage">图库</ImagePicker>
        <select v-model="mode" aria-label="编辑布局">
          <option value="split">分栏</option><option value="edit">仅编辑</option><option value="preview">仅预览</option>
        </select>
      </div>
      <div class="editor-split" :class="{ single: mode !== 'split' }">
        <div v-show="mode !== 'preview'">
          <label class="pane-label" for="post-body">Markdown 正文</label>
          <textarea id="post-body" ref="input" v-model="body" @select="remember" @blur="remember"
            @keyup="remember" @mouseup="remember" @input="remember" placeholder="从这里开始写作…"></textarea>
        </div>
        <section v-if="mode !== 'edit'">
          <h2 class="pane-label">实时预览</h2>
          <MarkdownContent :source="previewBody" />
        </section>
      </div>
    </fieldset>
    <footer class="controls">
      {{ count }} 字 · 预计阅读 {{ minutes(count) }} 分钟
      <span v-if="saved?.updated_at">最后保存 {{ new Date(saved.updated_at).toLocaleString() }}</span>
      <RouterLink target="_blank" to="/admin/login">登录状态</RouterLink>
    </footer>
    <WritingAssistant ref="ai" :start="start" :end="end" v-model:title="title" v-model:tags="tags"
      v-model:summary="summary" v-model:body="body" />
  </section>
</template>
