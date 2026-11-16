import { Component, type ReactNode } from "react"

// 화면을 그리다 오류가 나면 그 부분 대신 안내를 보인다 (F23-j).
// React는 그리는 중에 오류가 나면 화면 전체를 치운다. 공식 문서(react.dev의 Component, 'Catching rendering errors with an Error Boundary')의 말이다:
// "By default, if your application throws an error during rendering, React will remove its UI from the screen. To prevent this, you can wrap a part of your UI into an Error Boundary."
// 만드는 법도 그 문서를 따른다. static getDerivedStateFromError로 상태를 바꿔 안내를 그린다.
// 함수 컴포넌트로는 만들 수 없어 이 파일만 클래스다("There is currently no way to write an Error Boundary as a function component.").
// 어디를 감쌀지는 안내를 어디에 보이는 것이 맞는지로 정한다(같은 문서의 "consider where it makes sense to display an error message"):
// 상담사 화면은 사이드바를 남기고 본문만(AppLayout), 학생이 보는 화면은 화면째로(App), 그리고 맨 바깥에 하나(main).
// 잡는 것은 그리는 중의 오류뿐이다. 버튼을 누른 뒤의 코드나 서버의 답을 기다리는 코드의 오류는 여기로 오지 않는다(그때는 화면이 치워지지 않고, 화면마다 오류 문구를 보인다).
// 오류의 내용은 React가 브라우저 콘솔에 적는다. 다른 곳으로 보내지 않는다
type Props = {
  fallback: ReactNode // 오류가 났을 때 대신 보일 안내
  resetKey?: string // 이 값이 바뀌면 안내를 걷고 다시 그린다. 상담사 틀은 주소를 준다: 다른 메뉴로 옮기면 그 화면이 열린다
  children: ReactNode
}

type State = {
  failed: boolean // 안쪽을 그리다 오류가 났는가
  key: string | undefined // 그때의 resetKey. 바뀌었는지 견주려고 기억해 둔다
}

class ErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, key: this.props.resetKey }

  // 안쪽 어디선가 그리다 오류가 나면 React가 부른다. 돌려준 값이 state에 합쳐져, 다음에 그릴 때 안내가 나온다
  static getDerivedStateFromError() {
    return { failed: true }
  }

  // 그릴 때마다 React가 먼저 부른다. resetKey가 바뀌었으면(다른 화면으로 옮겼으면) 안내를 걷는다. 안 그러면 한 화면의 안내가 다른 화면까지 따라간다
  static getDerivedStateFromProps(props: Props, state: State) {
    return props.resetKey === state.key ? null : { failed: false, key: props.resetKey }
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

// 상담사 화면 하나가 열리지 않을 때 그 화면의 자리에 보이는 안내. 사이드바와 헤더는 그대로라 다른 메뉴로 갈 수 있다
export function ScreenTrouble() {
  return (
    <section className="trouble" role="alert">
      <h2>화면을 여는 중에 문제가 생겼습니다</h2>
      <p>저장한 자료는 그대로 있습니다. 다시 불러와도 같으면 다른 메뉴는 그대로 쓸 수 있습니다.</p>
      <button type="button" className="fill-button" onClick={() => window.location.reload()}>다시 불러오기</button>
    </section>
  )
}

// 맨 바깥의 안내: 로그인 화면이나 틀(사이드바) 자체를 그리지 못할 때. 로그인 화면과 같은 카드 모양이다
export function AppTrouble() {
  return (
    <main className="login-page" role="alert">
      <h1 className="brand">이음노트</h1>
      <section className="login">
        <h2>화면을 여는 중에 문제가 생겼습니다</h2>
        <p>저장한 자료는 그대로 있습니다.</p>
        <button type="button" className="fill-button" onClick={() => window.location.reload()}>다시 불러오기</button>
      </section>
    </main>
  )
}

export default ErrorBoundary
