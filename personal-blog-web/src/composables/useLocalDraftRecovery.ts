// 本地草稿恢复：按管理员和文章编号保存未提交的表单，重新打开时由本人选择恢复。
import { ref, watch, type Ref } from 'vue'

type DraftText = {
  title: string
  body: string
  tags: string
  summary: string
  cover: string
  category_id: number | null
  editVersion?: number
  requestId?: string
  requiresReview?: boolean
}

export function useLocalDraftRecovery(
  key: Readonly<Ref<string | null>>,
  text: Readonly<Ref<DraftText>>,
  dirty: Readonly<Ref<boolean>>,
  apply: (text: DraftText) => void,
) {
  const pending = ref<DraftText | null>(null)
  const unavailable = ref(false)
  let activeKey: string | null = null
  let lastWritten: string | null = null
  let pendingRaw: string | null = null

  // 只清除这一页写入或展示的副本，避免删除另一个标签页更新的内容。
  function removeCopy(raw: string | null) {
    if (!activeKey || raw === null) return
    try {
      if (localStorage.getItem(activeKey) === raw) localStorage.removeItem(activeKey)
    } catch {
      unavailable.value = true
    }
  }

  function clear() {
    removeCopy(pendingRaw ?? lastWritten)
    pendingRaw = null
    lastWritten = null
    pending.value = null
  }

  function restore() {
    if (pending.value === null) return
    const textToRestore = pending.value
    lastWritten = pendingRaw
    pendingRaw = null
    pending.value = null
    apply(textToRestore)
  }

  // 同一轮加载或保存的字段更新完成后，再读写浏览器副本。
  watch([key, text, dirty], ([nextKey, current, hasChanges]) => {
    if (activeKey !== nextKey) {
      activeKey = nextKey
      lastWritten = null
      pendingRaw = null
      pending.value = null
      unavailable.value = false
      if (!activeKey) return

      try {
        const raw = localStorage.getItem(activeKey)
        if (raw !== null) {
          const copy = JSON.parse(raw) as Partial<DraftText> | null
          if (typeof copy?.title === 'string' && typeof copy.body === 'string' &&
            typeof copy.tags === 'string') {
            // 旧副本缺少摘要和封面时，沿用当前服务器上的内容。
            const summary = typeof copy.summary === 'string' ? copy.summary : current.summary
            const cover = typeof copy.cover === 'string' ? copy.cover : current.cover
            const category_id = copy.category_id === null || typeof copy.category_id === 'number'
              ? copy.category_id : current.category_id
            if (copy.title !== current.title || copy.body !== current.body || copy.tags !== current.tags ||
                category_id !== current.category_id || summary !== current.summary || cover !== current.cover || copy.requiresReview) {
              pendingRaw = raw
              // 继续使用当初编辑的版本与首次保存编号，刷新也能检测冲突和安全重试。
              pending.value = {
                summary, cover, category_id,
                title: copy.title,
                body: copy.body,
                tags: copy.tags,
                editVersion: Number.isSafeInteger(copy.editVersion) ? copy.editVersion : undefined,
                requiresReview: copy.requiresReview === true,
                requestId: typeof copy.requestId === 'string' ? copy.requestId : undefined,
              }
            } else {
              removeCopy(raw)
            }
          }
        }
      } catch (error) {
        if (!(error instanceof SyntaxError)) unavailable.value = true
      }
    }

    if (!activeKey || pending.value) return
    if (!hasChanges) {
      clear()
      return
    }

    try {
      const raw = JSON.stringify(current)
      localStorage.setItem(activeKey, raw)
      lastWritten = raw
      unavailable.value = false
    } catch {
      unavailable.value = true
    }
  }, { immediate: true, flush: 'post' })

  return { pending, unavailable, restore, clear }
}
