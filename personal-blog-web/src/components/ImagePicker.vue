<!-- 通用选图按钮：在原页面打开图库并返回选中的站内地址。 -->
<script setup lang="ts">
import { ref } from 'vue'
import Gallery from './Gallery.vue'
const modal = ref<HTMLDialogElement>()
const emit = defineEmits<{ select: [url: string] }>()
function choose(url: string) {
  modal.value?.close()
  emit('select', url)
}
const opened = ref(false)
function open() {
  opened.value = true
  modal.value?.showModal()
}
</script>
<template>
  <button type="button" @click="open"><slot>选择图片</slot></button>
  <dialog ref="modal" class="paper panel picker" @close="opened = false">
    <button type="button" style="float:right" @click="modal?.close()">关闭</button>
    <Gallery v-if="opened" picking @pick="choose" />
  </dialog>
</template>
