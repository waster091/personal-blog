// 下载后台 ZIP 备份，在有权限或存储错误时保留后端提示。
import { adminFetch } from './interaction'

export async function downloadBackup(postId?: number | number[], job?: string) {
  const path = typeof postId === 'number' ? '/api/admin/posts/' + postId + '/export' : '/api/admin/backup'
  const response = await adminFetch(job ? '/api/admin/backups/' + job : path, Array.isArray(postId) ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids: postId }),
  } : {})
  if (!response.ok) {
    if (response.status === 401) throw new Error('登录已失效，请重新登录后再导出。')
    const result: { detail?: string } = await response.json().catch(() => ({}))
    throw new Error(result.detail ?? '暂时无法导出，请检查网络后重试。')
  }

  // 让浏览器保存 ZIP 文件，并在开始下载后释放临时地址。
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = job ? `blog-${job}.zip` : Array.isArray(postId) ? 'selected-posts.zip' : postId === undefined ? 'blog-backup.zip' : `post-${postId}.zip`
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
}
