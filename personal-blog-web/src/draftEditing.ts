// 编辑版本类型：让新建页、编辑页和冲突提示共享接口字段。
export type EditableDraft = {
  id: number
  title: string
  body: string
  tags: string[]
  summary: string
  cover: string
  category_id: number | null
  private: boolean
  due_at: string | null
  updated_at: string | null
  status: 'draft' | 'published'
  edit_version: number
  has_revision: boolean
}

// 区分编辑冲突与回收站、无待发布修改等其他 409。
export async function isEditConflict(response: Response): Promise<boolean> {
  if (response.status !== 409) return false
  const result = await response.clone().json().catch(() => null)
  return result?.detail?.code === 'edit_conflict'
}
