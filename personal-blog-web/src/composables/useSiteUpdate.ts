// 站点版本检测：对比当前前端与服务器构建版本，提醒访客手动刷新。
import { onMounted, onUnmounted, ref } from 'vue'

export function useSiteUpdate() {
  const updateAvailable = ref(false)
  let interval: number | undefined
  let checking = false

  async function checkVersion() {
    if (document.hidden || checking || updateAvailable.value) return
    checking = true
    try {
      const response = await fetch('/version.json', { cache: 'no-store' })
      if (!response.ok) return
      const latest: { version?: string } = await response.json()
      updateAvailable.value = Boolean(latest.version && latest.version !== __SITE_VERSION__)
    } catch {
      // 网络暂时不可用时等下次检测，避免干扰阅读或写作。
    } finally {
      checking = false
    }
  }

  onMounted(() => {
    if (!import.meta.env.PROD) return
    document.addEventListener('visibilitychange', checkVersion)
    interval = window.setInterval(checkVersion, 60_000)
    void checkVersion()
  })

  onUnmounted(() => {
    document.removeEventListener('visibilitychange', checkVersion)
    window.clearInterval(interval)
  })

  return { updateAvailable, refresh: () => window.location.reload() }
}
