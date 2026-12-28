<!-- 页面异常：根据状态提供返回和重试入口。 -->
<script setup lang="ts">
defineProps<{ code: number; message?: string }>()
</script>
<template>
  <section class="container notice stack" role="alert">
    <h1>{{ code }} · {{ code === 404 ? '页面不存在或已下架' : '暂时无法加载页面' }}</h1>
    <p v-if="message">{{ message }}</p>
    <div><button type="button" @click="$router.go(0)">重新加载</button></div>
    <RouterLink to="/">返回首页</RouterLink>
  </section>
</template>
