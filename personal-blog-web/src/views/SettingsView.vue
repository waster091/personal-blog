<!-- 后台设置：公开资料和网站展示选项共用加载流程，分别提交。 -->
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import ImagePicker from '../components/ImagePicker.vue'
import { api, preview, refreshSite, send, type Site } from '../site'
const profile = useRoute().path === '/admin/profile'
const form = ref<Site>()
const message = ref('')
const saving = ref(false)
const field = profile ? 'avatar' : 'background'

async function load() {
  message.value = ''
  try {
    form.value = await api<Site>('admin/site')
  } catch (error) {
    message.value = String(error)
  }
}
onMounted(load)

function setPicture(url: string) {
  if (form.value) form.value[field] = url
}

async function save() {
  if (!form.value || saving.value) return
  saving.value = true
  message.value = ''
  try {
    await send(profile ? 'admin/profile' : 'admin/settings', form.value)
    await refreshSite()
    message.value = '已保存'
  } catch (error) {
    message.value = String(error)
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <section class="stack">
    <h1>{{ profile ? '个人资料' : '网站设置' }}</h1>
    <p v-if="message" role="status">{{ message }} <button v-if="!form" @click="load">重试</button></p>
    <form v-if="form" class="paper panel" @submit.prevent="save">
      <fieldset :disabled="saving" class="stack settings">
        <div class="controls">
          <img v-if="form[field]" :src="preview(form[field])" style="max-height:100px;max-width:300px" alt="已选图片" />
          <ImagePicker @select="setPicture">{{ profile ? '选择头像' : '选择首页背景' }}</ImagePicker>
          <button type="button" v-if="form[field]" @click="form[field] = ''">清除图片</button>
        </div>
        <template v-if="profile">
          <label>公开昵称<input v-model.trim="form.nickname" maxlength="50" /></label>
          <label>个人简介<textarea v-model="form.bio" rows="7" maxlength="2000"></textarea></label>
          <label>GitHub 主页<input type="url" v-model.trim="form.github" placeholder="https://github.com/用户名" /></label>
        </template>
        <template v-else>
          <label>个性签名<input v-model.trim="form.signature" maxlength="200" /></label>
          <label><input type="checkbox" v-model="form.show_banner" /> 首页背景及签名</label>
          <label><input type="checkbox" v-model="form.show_profile" /> 首页个人资料</label>
          <label><input type="checkbox" v-model="form.show_tags" /> 首页热门标签</label>
        </template>
        <div><button type="submit">{{ saving ? '正在保存…' : '保存设置' }}</button></div>
      </fieldset>
    </form>
  </section>
</template>
