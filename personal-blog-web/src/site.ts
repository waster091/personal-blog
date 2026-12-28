// 站点共享数据与请求工具，统一反馈接口出错、登录过期和上传失败。
import { ref } from 'vue'
import { adminFetch, renew } from './interaction'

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
type PublicSite = Site & { categories: { id: number; name: string }[]; articles: number; tags: { tag: string; total: number }[] }
export const site = ref<PublicSite>()
export const siteError = ref('')

// 后端校验错误可能返回字段列表，界面只显示可读的错误信息。
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const request = path.startsWith('admin/') ? adminFetch : fetch
  const response = await request('/api/' + path, options)
  if (!response.ok) {
    if (response.status === 401) throw Error('登录已过期，请重新登录。')
    const data = await response.json().catch(() => null)
    const message = typeof data?.detail === 'string' ? data.detail : '请求失败，请检查输入后重试。'
    throw Object.assign(Error(message), { status: response.status })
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

// 同一次上传保留请求编号与原图地址。重试时复用已经传完的文件。
export type Transfer = { requestId: string; progress: number; original?: string }
function resize(bitmap: ImageBitmap, edge: number, quality: number) {
  const ratio = Math.min(1, edge / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(bitmap.width * ratio))
  canvas.height = Math.max(1, Math.round(bitmap.height * ratio))
  const context = canvas.getContext('2d')
  if (!context) throw Error('无法生成图片副本')
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(blob => {
      if (blob?.type === 'image/webp') resolve(blob)
      else reject(Error('浏览器暂不支持 WebP 压缩'))
    }, 'image/webp', quality)
  })
}

// 按实际传输字节更新进度，服务端确认全部写入后才显示 100%。
async function transfer(path: string, data: Blob, state: Transfer, progress: (bytes: number) => void,
                        filename?: string, retry = true): Promise<string> {
  const xhr = new XMLHttpRequest()
  xhr.open(filename ? 'POST' : 'PUT', '/api/admin/' + path)
  if (filename) {
    xhr.setRequestHeader('X-Image-Name', encodeURIComponent(filename))
    xhr.setRequestHeader('Idempotency-Key', state.requestId)
  }
  xhr.upload.onprogress = event => progress(event.loaded)
  xhr.responseType = 'json'
  xhr.timeout = 120000
  await new Promise<void>((resolve, reject) => {
    xhr.onload = () => resolve()
    xhr.onerror = xhr.ontimeout = () => reject(Error('上传中断，请重试'))
    xhr.send(data)
  })
  if (xhr.status === 401 && retry && await renew()) {
    return transfer(path, data, state, progress, filename, false)
  }
  if (xhr.status < 200 || xhr.status >= 300 || !xhr.response?.url) {
    throw Error(xhr.response?.detail || '图片上传失败，请重试')
  }
  return xhr.response.url
}

export async function upload(file: File, state: Transfer = { requestId: crypto.randomUUID(), progress: 0 }) {
  if (file.size > 5 * 1024 * 1024) throw Error('单张图片不能超过 5 MiB。')
  state.progress = 0
  const bitmap = await createImageBitmap(file)
  try {
    const thumb = await resize(bitmap, 320, 0.76)
    const display = await resize(bitmap, 1800, 0.84)
    // 小图压缩后若更大，正文直接使用原图。
    const useDisplay = display.size < file.size
    const total = file.size + thumb.size + (useDisplay ? display.size : 0)
    let sent = 0
    function progress(bytes: number) {
      state.progress = Math.min(99, Math.floor((sent + bytes) * 100 / total))
    }
    state.original ??= await transfer('images', file, state, progress, file.name)
    sent += file.size
    const path = state.original.replace('/api/images/', 'variants/')
    await transfer(path + '/thumb', thumb, state, progress)
    sent += thumb.size
    if (useDisplay) await transfer(path + '/display', display, state, progress)
    state.progress = 100
    return state.original
  } finally {
    bitmap.close()
  }
}

export function minutes(count: number) {
  return Math.max(1, Math.ceil(count / 400))
}
