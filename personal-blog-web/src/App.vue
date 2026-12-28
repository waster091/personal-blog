<!-- 站点外框：公共导航和后台菜单共用登录状态，写作时让出侧栏空间。 -->
<script setup lang="ts">
import ReLogin from './components/ReLogin.vue'
import { computed, onMounted, ref, watchEffect } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { useAdminSession } from './composables/useAdminSession'
import { useSiteUpdate } from './composables/useSiteUpdate'
import { api, refreshSite, site } from './site'

const route = useRoute()
const router = useRouter()
const { updateAvailable, refresh } = useSiteUpdate()
const { currentUsername, checkSession, checking, setCurrentUsername, sessionError } = useAdminSession()
const siteName = computed(() => currentUsername.value ? currentUsername.value + '网站' : '个人博客')
const adminPage = computed(() => route.path.startsWith('/admin/') && route.path !== '/admin/login')
const sidebar = computed(() => adminPage.value && !route.meta.editor && currentUsername.value)
const menu = ref<HTMLDetailsElement>()
const message = ref('')
const links = [
  ['dashboard', '控制台'], ['posts', '文章管理'], ['posts/new', '写文章'],
  ['tags', '标签管理'], ['images', '图片管理'], ['trash', '回收站'],
  ['categories', '分类管理'], ['operations', '运行与安全'],
  ['backup', '数据备份'], ['profile', '个人资料'], ['settings', '网站设置'],
] as const

watchEffect(() => { document.title = siteName.value })
router.afterEach(() => {
  if (menu.value) menu.value.open = false
  message.value = ''
})
onMounted(() => {
  void checkSession()
  void refreshSite()
})

// 先离开编辑页，让未保存提醒有机会阻止退出。
async function logout() {
  if (route.path !== '/' && await router.push('/')) return
  try {
    await api('admin/logout', { method: 'POST' })
    setCurrentUsername('')
  } catch {
    message.value = '退出失败，请重试。'
  }
}
</script>

<template>
  <ReLogin />
  <header class="site-header">
    <nav class="container navbar" aria-label="网站导航">
      <RouterLink class="brand" to="/">{{ siteName }}</RouterLink>
      <RouterLink to="/">首页</RouterLink>
      <RouterLink to="/archive">文章归档</RouterLink>
      <RouterLink to="/about">关于我</RouterLink>
      <RouterLink to="/#search">搜索</RouterLink>
      <template v-if="currentUsername">
        <RouterLink class="write-link" to="/admin/posts/new">写文章</RouterLink>
        <details ref="menu" class="account" @keydown.esc="menu?.removeAttribute('open')">
          <summary><img v-if="site?.avatar" class="avatar" :src="site.avatar" alt="" /> {{ currentUsername }}</summary>
          <div class="paper panel stack">
            <RouterLink v-for="[path,label] in links" :key="path" :to="'/admin/'+path">{{ label }}</RouterLink>
            <button type="button" @click="logout">退出登录</button>
          </div>
        </details>
      </template>
      <RouterLink v-else-if="!checking" to="/admin/login">登录</RouterLink>
    </nav>
  </header>
  <aside v-if="updateAvailable" class="container notice" aria-live="polite">
    网站已更新，请先保存正在编辑的内容。<button @click="refresh">刷新页面</button>
  </aside>
  <p v-if="message" class="notice" role="alert">{{ message }}</p>
  <main :class="{ 'admin-layout': sidebar }">
    <aside v-if="sidebar" class="paper panel stack admin-nav">
      <strong>博客管理系统</strong>
      <RouterLink v-for="[path,label] in links" :key="path" :to="'/admin/'+path">{{ label }}</RouterLink>
      <RouterLink to="/">返回首页</RouterLink>
    </aside>
    <section v-if="adminPage && !currentUsername" class="container notice">
      <span v-if="checking">正在确认登录状态…</span>
      <template v-else>{{ sessionError }} <RouterLink to="/admin/login">请先登录管理员账号</RouterLink></template>
    </section>
    <RouterView v-else v-slot="{ Component, route: page }">
      <component :is="Component" :key="page.path" />
    </RouterView>
  </main>
</template>
