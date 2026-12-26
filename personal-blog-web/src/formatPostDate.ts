// 格式化文章时间，按浏览器时区显示。
const postDateFormatter = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium',
  timeStyle: 'short',
})

export function formatPostDate(value: string): string {
  return postDateFormatter.format(new Date(value))
}
