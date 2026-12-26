// 把逗号分隔的输入转成标签数组，去掉空值和重复项。
export function parsePostTags(value: string): string[] {
  return [...new Set(value.split(/[,，]/).map(tag => tag.trim()).filter(Boolean))]
}
