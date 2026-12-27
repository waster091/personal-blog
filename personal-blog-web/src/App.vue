<!-- 站点外框：在阅读和写作页面之间提供统一导航。 -->
<script setup lang="ts">
import { computed, onMounted, watchEffect } from 'vue'
import { RouterLink, RouterView } from 'vue-router'
import { useAdminSession } from './composables/useAdminSession'
import { useSiteUpdate } from './composables/useSiteUpdate'

const { updateAvailable, refresh } = useSiteUpdate()

const { currentUsername, checkSession } = useAdminSession()

// 导航栏和浏览器标签页使用同一个站名。
const siteName = computed(() =>
  currentUsername.value ? `${currentUsername.value}网站` : '个人博客',
)
watchEffect(() => {
  document.title = siteName.value
})

onMounted(checkSession)
</script>

<template>
  <header class="site-header">
    <nav class="container navbar" aria-label="网站导航">
      <!-- 站名链接回到首页，其余链接进入写作和账号功能。 -->
      <RouterLink class="brand" to="/">{{ siteName }}</RouterLink>
      <RouterLink to="/admin/posts">管理后台</RouterLink>
      <RouterLink to="/admin/login">管理员账号</RouterLink>
      <RouterLink class="write-link" to="/admin/posts/new">写文章</RouterLink>
    </nav>
  </header>

  <aside v-if="updateAvailable" class="container notice" aria-live="polite">
    网站已更新。正在写文章时，可以先保存，再刷新页面。
    <button type="button" @click="refresh">刷新页面</button>
  </aside>

  <main>
    <RouterView v-slot="{ Component, route }">
      <component :is="Component" :key="route.name === 'admin-edit-post' ? route.path : undefined" />
    </RouterView>
  </main>
</template>
