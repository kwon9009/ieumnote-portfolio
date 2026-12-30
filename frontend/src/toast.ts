import { createContext, useContext } from "react"

// 알림은 components/Toast.tsx가 그린다. 컴포넌트 파일은 컴포넌트만 내보내야 해서(Fast Refresh) 여기에 둔다
export const ToastContext = createContext<(text: string) => void>(() => {})

export function useToast(): (text: string) => void {
  return useContext(ToastContext)
}
