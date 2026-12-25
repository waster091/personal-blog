<!-- 通用文章编辑器：同步标题和正文，在右侧显示当前 Markdown 预览。 -->
<script setup lang="ts">
import MarkdownContent from './MarkdownContent.vue'

// 让新建和编辑页面各自负责请求，表单只负责编辑内容。
const title = defineModel<string>('title', { required: true })
const body = defineModel<string>('body', { required: true })
</script>

<template>
  <div class="editor paper">
    <input v-model="title" class="editor-title" placeholder="输入文章标题" aria-label="标题"
      maxlength="200" required />
    <div class="editor-split">
      <div>
        <label class="pane-label" for="post-body">Markdown 正文</label>
        <textarea id="post-body" v-model="body" placeholder="从这里开始写作…" rows="14"></textarea>
      </div>
      <!-- 复用公开文章组件，保持编辑预览和最终排版一致。 -->
      <section>
        <h2 class="pane-label">实时预览</h2>
        <MarkdownContent :source="body" />
      </section>
    </div>
  </div>
</template>
