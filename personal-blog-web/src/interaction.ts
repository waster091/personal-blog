// 统一的操作反馈和重新登录入口。401 时等待同一管理员登录，再重试原请求一次。
import { ref } from 'vue'
import { ElMessage } from 'element-plus/es/components/message/index'
import { ElMessageBox } from 'element-plus/es/components/message-box/index'
import 'element-plus/theme-chalk/el-message.css'
import 'element-plus/theme-chalk/el-message-box.css'
import 'element-plus/theme-chalk/el-overlay.css'
import 'element-plus/theme-chalk/el-skeleton.css'
import 'element-plus/theme-chalk/el-skeleton-item.css'
import { useAdminSession } from './composables/useAdminSession'

export const notice = ElMessage
export async function confirmAction(message: string) {
  try {
    await ElMessageBox.confirm(message, '确认操作', {
      confirmButtonText: '确认', cancelButtonText: '取消', type: 'warning',
    })
    return true
  } catch {
    return false
  }
}

export const expired = ref(false)
let waiting: Promise<boolean> | undefined
let resolveLogin: ((ok: boolean) => void) | undefined

export function finishLogin(ok: boolean) {
  expired.value = false
  resolveLogin?.(ok)
  resolveLogin = undefined
  waiting = undefined
}

export function renew() {
  if (!waiting) {
    waiting = new Promise(resolve => { resolveLogin = resolve })
    expired.value = true
  }
  return waiting
}

export async function adminFetch(path: string, options?: RequestInit) {
  const response = await fetch(path, options)
  const { currentUsername } = useAdminSession()
  if (response.status === 401 && currentUsername.value && await renew()) {
    return fetch(path, options)
  }
  return response
}
