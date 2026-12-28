// 未保存修改提醒：供新建草稿页和编辑页共用，防止离开时丢失输入。

import { confirmAction } from '../interaction'
import { onBeforeRouteLeave } from 'vue-router'
// 导入 Vue 的监听、卸载清理和响应式引用类型。
import { onUnmounted, watch, type Ref } from 'vue'


// 根据页面传入的未保存状态，处理浏览器离开和站内跳转。
export function useUnsavedChangesWarning(hasUnsavedChanges: Readonly<Ref<boolean>>) {
  // 刷新或关闭标签页时，请浏览器显示自己的确认提示。
  function warnBeforeUnload(event: BeforeUnloadEvent) {
    event.preventDefault()
    event.returnValue = true
  }

  // 只有存在未保存修改时，才监听浏览器离开事件。
  watch(
    hasUnsavedChanges,
    (hasChanges) => {
      if (hasChanges) {
        window.addEventListener('beforeunload', warnBeforeUnload)
      } else {
        window.removeEventListener('beforeunload', warnBeforeUnload)
      }
    },
    { immediate: true },
  )

  // 点击站内链接离开时，允许取消跳转并继续编辑。
  onBeforeRouteLeave(() => {
    if (hasUnsavedChanges.value) {
      return confirmAction('还有未保存的修改，确定要离开吗？')
    }
  })

  // 页面销毁时清理监听，避免在其他页面继续弹出提示。
  onUnmounted(() => {
    window.removeEventListener('beforeunload', warnBeforeUnload)
  })
}