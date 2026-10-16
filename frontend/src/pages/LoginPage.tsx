import { Link } from "react-router"

// 로그인 화면
function LoginPage() {
    return (
        <section>
            <h2>로그인</h2>
            <p>여기에 로그인 폼이 들어갑니다.</p>
            <Link to="/students">학생 목록으로 (임시)</Link>
        </section>
    )
}

export default LoginPage
