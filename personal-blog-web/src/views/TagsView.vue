<!-- 标签管理：查看引用文章数，确认后全局重命名、合并或移除。 -->
<script setup lang="ts">
import { ElMessageBox } from 'element-plus/es/components/message-box/index'
import { confirmAction } from '../interaction'
import { onMounted, ref } from 'vue'
import { api, refreshSite, send } from '../site'
type Tag = { tag: string; total: number }
const tags = ref<Tag[]>([])
const message = ref('')
const busy = ref(false)

async function load() {
  busy.value = true
  message.value = ''
  try {
    tags.value = await api<Tag[]>('admin/tags')
  } catch (error) {
    message.value = String(error)
  } finally {
    busy.value = false
  }
}

// 同名目标将合并，移除仅解除标签关联。
async function change(item: Tag, remove = false) {
  const target = remove ? '' : await ElMessageBox.prompt('输入新名称，填入已有标签可合并', '管理标签', {
    inputValue: item.tag, confirmButtonText: '确定', cancelButtonText: '取消',
  }).then(result => result.value.trim()).catch(() => undefined)
  if (target === undefined || (!remove && !target) || item.tag === target) return
  const action = remove ? '移除' : tags.value.some(t => t.tag === target) ? '合并' : '重命名'
  if (!await confirmAction(`确定${action}「${item.tag}」${target ? '至「'+target+'」' : ''}？将同步修改 ${item.total} 篇文章，包括公开版、修改稿和回收站。`)) return
  busy.value = true
  try {
    await send('admin/tags', { source: item.tag, target })
    await load()
    if (!message.value) message.value = action + '成功'
    void refreshSite()
  } catch (error) {
    message.value = String(error)
  } finally {
    busy.value = false
  }
}
onMounted(load)
</script>
<template>
  <section class="stack">
    <h1>标签管理</h1>
    <p role="status" v-if="message">{{ message }} <button @click="load">刷新</button></p>
    <p v-if="!tags.length && !busy">暂无标签</p>
    <ul class="post-table paper" v-if="tags.length">
      <li v-for="item in tags" :key="item.tag">
        <strong>{{ item.tag }}</strong><span>{{ item.total }} 篇</span>
        <div class="row-actions">
          <button :disabled="busy" @click="change(item)">重命名 / 合并</button>
          <button :disabled="busy" @click="change(item, true)">移除</button>
        </div>
      </li>
    </ul>
  </section>
</template>
