import { Component, type ReactNode } from "react"

// 그리는 중에 오류가 나면 그 부분 대신 안내를 보여 준다. Error Boundary는 함수 컴포넌트로 만들 수 없어 클래스로 쓴다
// 이벤트 처리나 비동기 코드의 오류는 여기서 잡히지 않는다
type Props = {
  fallback: ReactNode
  resetKey?: string // 값이 바뀌면 다시 그린다. AppLayout은 주소를 준다
  children: ReactNode
}

type State = {
  failed: boolean
  key: string | undefined // 오류가 났을 때의 resetKey
}

class ErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, key: this.props.resetKey }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  // 다른 화면으로 옮기면 안내를 지운다
  static getDerivedStateFromProps(props: Props, state: State) {
    return props.resetKey === state.key ? null : { failed: false, key: props.resetKey }
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

// 상담사 화면 하나가 열리지 않을 때. 사이드바는 그대로 있다
export function ScreenTrouble() {
  return (
    <section className="trouble" role="alert">
      <h2>화면을 여는 중에 문제가 생겼습니다</h2>
      <p>저장한 자료는 그대로 있습니다. 다시 불러와도 같으면 다른 메뉴는 그대로 쓸 수 있습니다.</p>
      <button type="button" className="fill-button" onClick={() => window.location.reload()}>
        다시 불러오기
      </button>
    </section>
  )
}

// 로그인 화면이나 레이아웃이 열리지 않을 때
export function AppTrouble() {
  return (
    <main className="login-page" role="alert">
      <h1 className="brand">이음노트</h1>
      <section className="login">
        <h2>화면을 여는 중에 문제가 생겼습니다</h2>
        <p>저장한 자료는 그대로 있습니다.</p>
        <button type="button" className="fill-button" onClick={() => window.location.reload()}>
          다시 불러오기
        </button>
      </section>
    </main>
  )
}

export default ErrorBoundary
