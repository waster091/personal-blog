// 站点共享数据与请求工具，统一反馈接口出错、登录过期和上传失败。
import { ref } from 'vue'

export type Site = {
  nickname: string
  bio: string
  avatar: string
  github: string
  background: string
  signature: string
  show_banner: boolean
  show_profile: boolean
  show_tags: boolean
}
type PublicSite = Site & { articles: number; tags: { tag: string; total: number }[] }
export const site = ref<PublicSite>()
export const siteError = ref('')

// 后端校验错误可能返回字段列表，界面只显示可读的错误信息。
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api/' + path, options)
  if (!response.ok) {
    if (response.status === 401) throw Error('登录已过期，请重新登录。')
    const data = await response.json().catch(() => null)
    throw Error(typeof data?.detail === 'string' ? data.detail : '请求失败，请检查输入后重试。')
  }
  return response.json()
}

export function send<T>(path: string, data: unknown, method = 'PUT') {
  return api<T>(path, {
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
}

export async function refreshSite() {
  siteError.value = ''
  try {
    site.value = await api<PublicSite>('site')
  } catch {
    siteError.value = '个人资料暂时无法加载。'
  }
}

// 预览私有配图走后台接口，保存正文时始终写入公开相对路径。
export function preview(url: string) {
  return url.replace('/api/images/', '/api/admin/images/')
}

export async function upload(file: File) {
  if (file.size > 5 * 1024 * 1024) throw Error('单张图片不能超过 5 MiB。')
  const result = await api<{ url: string }>('admin/images', {
    method: 'POST', body: file, headers: { 'X-Image-Name': encodeURIComponent(file.name) },
  })
  return result.url
}

export function minutes(count: number) {
  return Math.max(1, Math.ceil(count / 400))
}
