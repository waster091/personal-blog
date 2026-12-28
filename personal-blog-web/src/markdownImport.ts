// 读取本地 Markdown，保留原文，识别标题并列出需要重新上传的本地图片。
export async function readMarkdown(file: File) {
  if (!/\.md$/i.test(file.name)) throw Error('请选择 .md 文件')
  const body = (await file.text()).replace(/^\uFEFF/, '')
  const content = body.replace(/^ {0,3}(```|~~~)[^\n]*\n[\s\S]*?^ {0,3}\1[ \t]*\r?$/gm, '')
  const heading = content.match(/^ {0,3}#[ \t]+(.+?)\s*#*[ \t]*$/m)?.[1]
    ?? content.match(/^([^\n]+)\r?\n=+[ \t]*$/m)?.[1]
  const title = heading?.trim() || file.name.slice(0, -3).trim()
  if (!title || title.length > 200) throw Error(file.name + ' 的标题需要 1 到 200 个字符。')
  const local = new Set<string>()
  for (const match of content.matchAll(/!\[[^\]]*\]\(([^)\n]+)\)|<img\b[^>]*\bsrc=["']([^"']+)["']|^\s*\[[^\]]+\]:\s*(\S+)/gim)) {
    const url = (match[1] ?? match[2] ?? match[3] ?? '').trim().replace(/^<|>$/g, '')
    if (url && !/^(?:https?:|data:|\/\/|\/api\/images\/)/i.test(url)) local.add(url)
  }
  return { draft: { title, body }, local: [...local].map(url => file.name + ' · ' + url) }
}
