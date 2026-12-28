<!-- 图库和选图器：上传、检索、预览、查看引用，隐藏仅影响图库列表。 -->
<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { api, preview, send, upload, type Transfer } from '../site'
const props = defineProps<{ picking?: boolean }>()
const emit = defineEmits<{ pick: [url: string] }>()
type Picture = { thumb_url: string; bytes: number | null; url: string; name: string; hidden: boolean; refs: string[] }
const pictures = ref<Picture[]>([])
const query = ref('')
const hidden = ref(false)
const message = ref('')
const busy = ref(false)
const visible = computed(() => pictures.value.filter(pic =>
  pic.hidden === hidden.value &&
  [pic.name, pic.url, ...pic.refs].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()),
))

const failedLoad = ref(false)
async function load() {
  failedLoad.value = false
  busy.value = true
  try {
    message.value = ''
    pictures.value = await api<Picture[]>('admin/images')
  } catch (error) {
    failedLoad.value = true
    message.value = String(error)
  } finally {
    busy.value = false
  }
}

// 串行处理，避免批量解码高分辨率图片占用过多内存。一张失败不阻塞下一张。
type Item = Transfer & { file: File; error: string }
const queue = ref<Item[]>([])
let active = true
onBeforeUnmount(() => { active = false })

async function process(items: Item[]) {
  if (busy.value) return
  busy.value = true
  try {
    for (const item of items) {
      if (!active) return
      item.error = ''
      try {
        const url = await upload(item.file, item)
        if (!active) return
        if (props.picking && queue.value.length === 1) {
          emit('pick', url)
          return
        }
        query.value = ''
        hidden.value = false
      } catch (error) {
        item.error = String(error)
      }
    }
    if (active) await load()
  } finally {
    busy.value = false
  }
}
function add(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length || busy.value) return
  queue.value = queue.value.filter(item => item.error)
  const start = queue.value.length
  queue.value.push(...files.map(file => ({ file, requestId: crypto.randomUUID(), progress: 0, error: '' })))
  void process(queue.value.slice(start))
}

// 只对旧记录补录原图大小，成功的记录下次会自动跳过。
const unknown = computed(() => pictures.value.filter(pic => pic.bytes === null))
async function measure() {
  if (busy.value) return
  busy.value = true
  const items = unknown.value
  let failed = 0
  try {
    for (const [index, pic] of items.entries()) {
      if (!active) return
      message.value = `正在读取原图大小 ${index + 1} / ${items.length}`
      try {
        const result = await api<{ bytes: number }>('admin/images/' + pic.url.split('/').pop() + '/measure',
          { method: 'POST' })
        pic.bytes = result.bytes
      } catch {
        failed++
      }
    }
    message.value = failed ? `${failed} 张图片读取失败，可再次补录。` : '图片大小已更新。'
  } finally {
    busy.value = false
  }
}

// 隐藏后仍可通过原有引用访问，恢复时复用原网址。
async function toggle(pic: Picture) {
  busy.value = true
  try {
    await send('admin/images', { url: pic.url, hidden: !pic.hidden })
    pic.hidden = !pic.hidden
    message.value = pic.hidden ? '已隐藏，原有引用仍有效。' : '已恢复。'
  } catch (error) {
    message.value = String(error)
  } finally {
    busy.value = false
  }
}

async function copy(pic: Picture, markdown: boolean) {
  const value = markdown ? '![文章配图](' + pic.url + ')' : location.origin + pic.url
  try {
    await navigator.clipboard.writeText(value)
    message.value = '已复制。公开页面引用后访客可访问图片。'
  } catch {
    window.prompt('请手动复制', value)
  }
}
onMounted(load)
</script>
<template>
  <section class="stack">
    <h1>{{ picking ? '选择图片' : '图片管理' }}</h1>
    <div class="controls">
      <input type="search" v-model="query" placeholder="搜索图片名或引用文章" />
      <label v-if="!picking"><input type="checkbox" v-model="hidden" /> 查看已隐藏</label>
      <button type="button" v-if="!picking && unknown.length" :disabled="busy" @click="measure">
        补录旧图大小（{{ unknown.length }}）
      </button>
      <label>上传图片 <input type="file" :multiple="!picking" accept="image/png,image/jpeg,image/webp" :disabled="busy" @change="add" /></label>
    </div>
    <div class="controls" v-for="item in queue" :key="item.requestId">
      {{ item.file.name }}
      <progress :value="item.progress" max="100"></progress> {{ item.progress }}%
      <span v-if="item.error">{{ item.error }}</span>
      <button v-if="item.error" type="button" :disabled="busy" @click="process([item])">重试此图</button>
    </div>
    <button v-if="failedLoad" type="button" @click="load">重新加载图库</button>
    <span v-if="message" role="status">{{ message }}</span>
    <p v-if="!busy && !visible.length">没有匹配的图片</p>
    <div class="gallery-grid">
      <article v-for="pic in visible" :key="pic.url" class="paper panel stack">
        <a :href="preview(pic.url)" target="_blank" rel="noopener">
          <img :src="preview(pic.thumb_url || pic.url)" loading="lazy" :alt="pic.name" />
        </a>
        <strong>{{ pic.name }}</strong>
        <small>原图 {{ pic.bytes === null ? '大小未知' : (pic.bytes / 1024).toFixed(1) + ' KiB' }}</small>
        <button v-if="picking" :disabled="busy" type="button" @click="emit('pick', pic.url)">使用这张图片</button>
        <template v-else>
          <details>
            <summary>查看引用（{{ pic.refs.length }}）</summary>
            <div v-for="item in pic.refs" :key="item">{{ item }}</div>
          </details>
          <div class="controls">
            <button type="button" @click="copy(pic,false)">复制链接</button>
            <button type="button" @click="copy(pic,true)">复制 Markdown</button>
            <button type="button" :disabled="busy" @click="toggle(pic)">{{ pic.hidden ? '恢复' : '隐藏' }}</button>
          </div>
        </template>
      </article>
    </div>
  </section>
</template>
<style scoped>
.gallery-grid { display: grid; grid-template-columns: repeat(auto-fill,minmax(230px,1fr)); gap: 16px }
.gallery-grid img { width: 100%; height: 156px; object-fit: contain }
</style>
