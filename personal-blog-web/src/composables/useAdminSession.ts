// 管理员会话：让站点导航和登录页共享后端确认的登录状态。
import { readonly, ref } from 'vue'

const currentUsername = ref('')
const checking = ref(false)
const sessionError = ref('')

// 登录或退出成功后立即更新全站使用的名字。
function setCurrentUsername(username: string) {
  currentUsername.value = username
  sessionError.value = ''
}

// 刷新页面后查询现有会话，401 表示当前访客没有登录。
async function checkSession() {
  if (checking.value) return

  checking.value = true
  sessionError.value = ''
  try {
    const response = await fetch('/api/admin/me')
    if (response.status === 401) {
      setCurrentUsername('')
      return
    }
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }

    const admin = await response.json()
    setCurrentUsername(admin.username)
  } catch (error) {
    sessionError.value = '暂时无法确认登录状态。'
    console.error(error)
  } finally {
    checking.value = false
  }
}

export function useAdminSession() {
  return {
    currentUsername: readonly(currentUsername),
    checking: readonly(checking),
    sessionError: readonly(sessionError),
    setCurrentUsername,
    checkSession,
  }
}
