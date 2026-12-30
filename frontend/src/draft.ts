import { useEffect, useId } from "react"

// 저장하지 않은 글이 있는 양식. 창을 닫거나 화면을 옮길 때 한 번 묻는다
const drafts = new Set<string>()
export const LEAVE_MESSAGE = "저장하지 않았습니다. 나가면 적은 내용이 사라집니다. 나갈까요?"

export function hasDraft(): boolean {
  return drafts.size > 0
}

export function confirmLeave(): boolean {
  return !hasDraft() || window.confirm(LEAVE_MESSAGE)
}

// dirty가 true인 동안 등록해 둔다
export function useDraft(dirty: boolean) {
  const id = useId()
  useEffect(() => {
    if (dirty) {
      drafts.add(id)
    } else {
      drafts.delete(id)
    }
    return () => {
      drafts.delete(id)
    }
  }, [id, dirty])
}
