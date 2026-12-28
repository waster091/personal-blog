<!-- 个人资料：在首页侧栏和关于我页面复用同一份公开信息。 -->
<script setup lang="ts">
import { site, siteError, refreshSite } from '../site'
</script>

<template>
  <section v-if="site" class="paper panel stack">
    <img v-if="site.avatar" class="avatar large" :src="site.avatar" alt="作者头像" />
    <strong>{{ site.nickname || '博客作者' }}</strong>
    <div v-if="site.bio" style="white-space:pre-wrap">{{ site.bio }}</div>
    <RouterLink to="/archive">{{ site.articles }} 篇文章 · {{ site.tags.length }} 个标签</RouterLink>
    <a v-if="site.github" :href="site.github" target="_blank" rel="noopener">GitHub</a>
  </section>
  <p v-else role="status">{{ siteError || '加载中…' }} <button v-if="siteError" @click="refreshSite">重试</button></p>
</template>
