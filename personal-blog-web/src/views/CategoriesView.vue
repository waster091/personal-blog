<!-- 分类管理：为文章建立单选分类，删除时仅解除关联。 -->
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { api, refreshSite, send } from '../site'
import { confirmAction, notice } from '../interaction'

type Category = { id: number; name: string }
const items = ref<Category[]>([])
const name = ref('')
const editing = ref<number>()
const busy = ref(false)
const error = ref('')

async function load() {
  error.value = ''
  try {
    items.value = await api<Category[]>('admin/categories')
  } catch (e) {
    error.value = String(e)
  }
}

function edit(item?: Category) {
  editing.value = item?.id
  name.value = item?.name ?? ''
}

// 修改分类后刷新首页筛选候选项。
async function change(remove?: Category) {
  if (busy.value) return
  if (remove && !await confirmAction(`删除「${remove.name}」？关联文章将变为未分类。`)) return
  busy.value = true
  try {
    if (remove) await api('admin/categories/' + remove.id, { method: 'DELETE' })
    else if (editing.value) await send('admin/categories/' + editing.value, { name: name.value.trim() })
    else await send('admin/categories', { name: name.value.trim() }, 'POST')
    edit()
    notice.success(remove ? '分类已删除' : '分类已保存')
    await Promise.all([load(), refreshSite()])
  } catch (e) {
    notice.error(String(e))
  } finally {
    busy.value = false
  }
}
onMounted(load)
</script>
<template>
  <section class="stack">
    <h1>分类管理</h1>
    <form class="controls" @submit.prevent="change()">
      <input required v-model="name" maxlength="50" placeholder="分类名称" :disabled="busy" />
      <button :disabled="busy || !name.trim()">{{ editing ? '保存名称' : '添加分类' }}</button>
      <button v-if="editing" type="button" @click="edit()">取消</button>
    </form>
    <p v-if="error">{{ error }} <button @click="load">重试</button></p>
    <ul v-else class="post-table paper">
      <li v-for="item in items" :key="item.id">
        <strong>{{ item.name }}</strong>
        <button :disabled="busy" @click="edit(item)">重命名</button>
        <button :disabled="busy" @click="change(item)">删除</button>
      </li>
    </ul>
  </section>
</template>
