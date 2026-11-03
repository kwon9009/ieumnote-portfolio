import { useEffect, useId } from "react"

// 적다 만 글 (결정 69): 양식마다 '닫으면 잃는 게 있다'를 여기 한 곳에 적어 두고, 창을 닫거나(Modal) 다른 화면으로 가거나(사이드바) 탭을 닫을 때(beforeunload) 한 번 묻는다.
// 새 상담일지 창(LogForm)은 열려 있는 동안 늘 등록(글을 안 적었어도 묻는다 — 사용자 리뷰 3차), 고치기 · 학생 정보 · 사례개념화 · 종결은 바꾼 게 있을 때만.
// 묻는 자리는 나가는 동작을 일으키는 곳(취소 버튼, 창 바깥, Esc, 메뉴, 로그아웃)이고 상태를 닫는 함수는 묻지 않는다 — 두 번 묻지 않게
const drafts = new Set<string>()
export const LEAVE_MESSAGE = "저장하지 않았습니다. 나가면 적은 내용이 지워집니다. 나갈까요?"

export function hasDraft(): boolean {
  return drafts.size > 0
}

// 나가도 되는가: 적던 글이 없으면 바로, 있으면 한 번 묻는다
export function confirmLeave(): boolean {
  return !hasDraft() || window.confirm(LEAVE_MESSAGE)
}

// 양식이 쓰는 훅: dirty가 참인 동안 등록되고(늘 물으려면 true), 양식이 사라지면(저장 · 취소) 빠진다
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
