<!-- 管理员账户与运维：修改密码、检查服务配置、按时间查看操作记录。 -->
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, send } from '../site'
import { confirmAction, notice } from '../interaction'
import { useAdminSession } from '../composables/useAdminSession'

type Log = { id: number; actor: string; action: string; detail: string; created_at: string }
const logs = ref<Log[]>([])
const more = ref(false)
const reading = ref(false)
const health = ref<Record<string, string>>()
const router = useRouter()
const { setCurrentUsername } = useAdminSession()
const oldPassword = ref('')
const password = ref('')
const repeat = ref('')
const changing = ref(false)

async function check() {
  health.value = undefined
  try {
    health.value = await api('admin/health')
  } catch {
    health.value = { 服务状态: '无法读取，请检查服务和数据库连接后重试' }
  }
}

// 用最后一条日志的编号翻页，防止新操作导致重复。
async function load(append = false) {
  if (reading.value) return
  reading.value = true
  try {
    const page = await api<Log[]>('admin/events' + (append ? '?before=' + logs.value.at(-1)?.id : ''))
    logs.value = append ? [...logs.value, ...page] : page
    more.value = page.length === 50
  } catch (e) {
    notice.error(String(e))
  } finally {
    reading.value = false
  }
}

async function changePassword() {
  if (changing.value) return
  if (password.value !== repeat.value) return notice.error('两次新密码输入不一致')
  if (!await confirmAction('修改密码后所有设备都需要重新登录，确定继续？')) return
  changing.value = true
  try {
    await send('admin/password', { old_password: oldPassword.value, new_password: password.value })
    oldPassword.value = password.value = repeat.value = ''
    setCurrentUsername('')
    notice.success('密码已更新，请重新登录')
    await router.replace('/admin/login')
  } catch (e) {
    notice.error(String(e))
  } finally {
    changing.value = false
  }
}
onMounted(() => {
  void load()
  void check()
})
</script>
<template>
  <section class="stack">
    <h1>管理员与运行状态</h1>
    <div class="paper panel stack">
      <h2>运行状态</h2>
      <div class="controls">
        <span v-for="(state, service) in health" :key="service">{{ service }} · {{ state }}</span>
        <button :disabled="!health" @click="check">{{ health ? '重新检查' : '检查中…' }}</button>
      </div>
    </div>
    <form class="paper panel stack" @submit.prevent="changePassword">
      <h2>修改密码</h2>
      <div class="controls">
        <input required v-model="oldPassword" type="password" autocomplete="current-password" placeholder="原密码" maxlength="256" />
        <input required v-model="password" type="password" autocomplete="new-password" placeholder="新密码（至少 8 位）" minlength="8" maxlength="256" />
        <input required v-model="repeat" type="password" autocomplete="new-password" placeholder="确认新密码" maxlength="256" />
        <button :disabled="changing">修改并退出登录</button>
      </div>
    </form>
    <div class="paper panel stack">
      <div class="controls"><h2>操作日志</h2><button :disabled="reading" @click="load()">刷新</button></div>
      <table>
        <thead><tr><th>时间</th><th>操作人</th><th>操作</th><th>对象</th></tr></thead>
        <tbody><tr v-for="item in logs" :key="item.id">
          <td>{{ new Date(item.created_at).toLocaleString() }}</td><td>{{ item.actor }}</td>
          <td>{{ item.action }}</td><td>{{ item.detail }}</td>
        </tr></tbody>
      </table>
      <button v-if="more" :disabled="reading" @click="load(true)">加载更早记录</button>
    </div>
  </section>
</template>
<style scoped>
table { table-layout: fixed; text-align: left; overflow-wrap: anywhere }
td, th { padding: 8px; border-bottom: 1px solid var(--border) }
</style>
