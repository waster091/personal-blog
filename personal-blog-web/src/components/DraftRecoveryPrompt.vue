<!-- 草稿恢复提示：打开编辑器时，可继续写浏览器里保留的内容或丢弃副本。 -->
<script setup lang="ts">
defineProps<{ unavailable: boolean; pending: boolean }>()
defineEmits<{ restore: []; discard: [] }>()
</script>

<template>
  <div v-if="pending" class="notice">
    <p>找到了这个浏览器保留的未保存内容。</p>
    <div class="editor-actions">
      <button type="button" @click="$emit('restore')">恢复未保存内容</button>
      <button type="button" @click="$emit('discard')">丢弃本地副本</button>
    </div>
  </div>
  <p v-if="unavailable" class="notice" role="status">
    浏览器暂时无法保存本地副本，请手动保存到博客。
  </p>
</template>
