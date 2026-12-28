<!-- 会话失效时保留页面，使用原账号重新登录。 -->
<script setup lang="ts">
import { ref, watch } from 'vue'
import { expired, finishLogin } from '../interaction'
import { useAdminSession } from '../composables/useAdminSession'
const { currentUsername } = useAdminSession()
const dialog = ref<HTMLDialogElement>()
const password = ref('')
const message = ref('')
const busy = ref(false)
watch(expired, value => {
  password.value = ''
  message.value = ''
  if (value) dialog.value?.showModal()
  else dialog.value?.close()
})

async function login() {
  if (busy.value) return
  busy.value = true
  try {
    const response = await fetch('/api/admin/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: currentUsername.value, password: password.value }),
    })
    if (!response.ok) {
      message.value = response.status === 401 ? '密码错误，请重试。' : '登录失败，请重试。'
      return
    }
    finishLogin(true)
  } catch {
    message.value = '无法连接服务器。'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <dialog ref="dialog" class="paper panel" @cancel.prevent="!busy && finishLogin(false)">
    <form class="stack" @submit.prevent="login">
      <strong>{{ currentUsername }}，登录已过期</strong>
      <p>重新登录后继续刚才的操作。</p>
      <input type="password" required autofocus v-model="password" autocomplete="current-password" aria-label="密码" />
      <span role="alert">{{ message }}</span>
      <div class="controls">
        <button :disabled="busy">重新登录</button>
        <button type="button" :disabled="busy" @click="finishLogin(false)">稍后处理</button>
      </div>
    </form>
  </dialog>
</template>
