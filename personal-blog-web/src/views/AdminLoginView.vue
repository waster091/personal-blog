<!-- 管理员登录页：收集账号和密码，调用登录接口，并显示登录结果。 -->
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ElInput } from 'element-plus/es/components/input/index'
import { ElButton } from 'element-plus/es/components/button/index'
import { useAdminSession } from '../composables/useAdminSession'

// 保存表单输入、提交状态和页面提示。
const username = ref('')
const password = ref('')
const isSubmitting = ref(false)
const message = ref('')
// 登录页打开时确认会话，登录和退出的结果会同步到导航栏。
const { currentUsername, sessionError, checking, setCurrentUsername, checkSession } = useAdminSession()
onMounted(checkSession)

// 提交管理员账号和密码，根据后端响应显示登录结果。
async function submitLogin() {
  isSubmitting.value = true
  message.value = ''

  try {
    const response = await fetch('/api/admin/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: username.value.trim(),
        password: password.value,
      }),
    })

    // 区分账号校验失败和其他接口错误。
    if (response.status === 401) {
      message.value = '用户名或密码错误。'
      return
    }

    if (!response.ok) {
      message.value = `登录失败（HTTP ${response.status}）。`
      return
    }

    const admin = await response.json()
    // 登录成功后立即显示身份，清除之前的检查错误。
    setCurrentUsername(admin.username)
    password.value = ''
    message.value = '登录成功。'
  } catch (error) {
    // 请求发送失败时，页面给出提示，控制台保留具体错误。
    message.value = '无法完成登录请求，请检查后端是否启动。'
    console.error(error)
  } finally {
    // 请求结束后恢复按钮，包括失败和提前返回的情况。
    isSubmitting.value = false
  }
}
// 记录退出请求是否正在处理，防止重复点击。
const isLoggingOut = ref(false)

// 调用退出接口，成功后清除页面上的管理员身份。
async function logout() {
  isLoggingOut.value = true
  message.value = ''

  try {
    const response = await fetch('/api/admin/logout', {
      method: 'POST',
    })

    // 后端确认退出成功后，再更新页面状态。
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }

    setCurrentUsername('')
    password.value = ''
    message.value = '已退出登录。'
  } catch (error) {
    // 保留当前页面身份，提示用户重试。
    message.value = '退出请求失败，请重试。'
    console.error(error)
  } finally {
    isLoggingOut.value = false
  }
}
</script>

<template>
  <div class="container">
    <section class="login-box paper">
      <h1>{{ currentUsername ? '管理员账号' : '管理员登录' }}</h1>
      <p v-if="checking" role="status">正在确认登录状态…</p>
      <!-- 会话有效时可直接进入后台，或在这里结束会话。 -->
      <div v-else-if="currentUsername" class="login-fields">
        <p>当前管理员 {{ currentUsername }}</p>
        <RouterLink to="/admin/dashboard">进入控制台</RouterLink>
        <RouterLink to="/admin/posts">管理文章</RouterLink>
        <ElButton :loading="isLoggingOut" @click="logout">退出登录</ElButton>
      </div>

      <!-- 保留浏览器自动填充和回车提交，密码可以按需显示。 -->
      <form v-else class="login-fields" @submit.prevent="submitLogin">
        <label for="username">用户名</label>
        <ElInput id="username" v-model="username"
          placeholder="请输入用户名" autocomplete="username" required />
        <label for="password">密码</label>
        <ElInput id="password" v-model="password" type="password" show-password
          placeholder="请输入密码" autocomplete="current-password" required />
        <ElButton type="primary" native-type="submit" :loading="isSubmitting">登录</ElButton>
      </form>
      <p v-if="sessionError || message" role="status">{{ sessionError || message }}</p>
    </section>
  </div>
</template>
