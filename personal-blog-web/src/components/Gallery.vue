<!-- 图库和选图器：上传、检索、预览、查看引用，隐藏仅影响图库列表。 -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, preview, send, upload } from '../site'
const props = defineProps<{ picking?: boolean }>()
const emit = defineEmits<{ pick: [url: string] }>()
type Picture = { url: string; name: string; hidden: boolean; refs: string[] }
const pictures = ref<Picture[]>([])
const query = ref('')
const hidden = ref(false)
const message = ref('')
const busy = ref(false)
const visible = computed(() => pictures.value.filter(pic =>
  pic.hidden === hidden.value &&
  [pic.name, pic.url, ...pic.refs].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()),
))

async function load() {
  busy.value = true
  try {
    pictures.value = await api<Picture[]>('admin/images')
  } catch (error) {
    message.value = String(error)
  } finally {
    busy.value = false
  }
}

async function add(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || busy.value) return
  busy.value = true
  message.value = '上传中…'
  try {
    const url = await upload(file)
    if (props.picking) {
      emit('pick', url)
      return
    }
    query.value = ''
    hidden.value = false
    message.value = '已上传'
    await load()
  } catch (error) {
    message.value = String(error)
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
      <label>上传图片 <input type="file" accept="image/png,image/jpeg,image/webp" :disabled="busy" @change="add" /></label>
    </div>
    <span v-if="message" role="status">{{ message }}</span>
    <p v-if="!busy && !visible.length">没有匹配的图片</p>
    <div class="gallery-grid">
      <article v-for="pic in visible" :key="pic.url" class="paper panel stack">
        <a :href="preview(pic.url)" target="_blank" rel="noopener">
          <img :src="preview(pic.url)" loading="lazy" :alt="pic.name" />
        </a>
        <strong>{{ pic.name }}</strong>
        <button v-if="picking" type="button" @click="emit('pick', pic.url)">使用这张图片</button>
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
