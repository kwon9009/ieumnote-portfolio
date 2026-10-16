import { Link } from "react-router"

// 학생 목록 화면
function StudentsPage() {
    return (
        <section>
            <h2>학생 목록</h2>
            <ul>
                <li><Link to="/cases/1">케이스 1번 (임시)</Link></li>
                <li><Link to="/cases/2">케이스 2번 (임시)</Link></li>
            </ul>
            <Link to="/login">로그인 화면으로 (임시)</Link>
        </section>
    )
}

export default StudentsPage
