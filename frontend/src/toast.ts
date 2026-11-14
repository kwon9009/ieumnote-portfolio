import { createContext, useContext } from "react"

// 잠깐 뜨는 알림을 띄우는 함수 (F22-f). 화면은 useToast()로 받아 toast("내일 14:00 일정을 잡았습니다.")처럼 부른다.
// 알림을 그리는 쪽은 components/Toast.tsx다. 부품 파일은 부품만 내보내야 해서(빠른 새로고침) 함수와 맥락은 여기에 둔다
export const ToastContext = createContext<(text: string) => void>(() => {})

export function useToast(): (text: string) => void {
  return useContext(ToastContext)
}
