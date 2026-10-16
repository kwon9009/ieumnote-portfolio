import { Link, useParams} from "react-router"

// 케이스 상세 화면
function CasePage() {
    const { caseId } = useParams() // 주소 /cases/:caseId의 :caseId 자리에 들어온 값 (글자로 들어온다)

    return (
        <section>
            <h2>케이스 {caseId}번</h2>
            <Link to="/students">← 학생 목록으로</Link>
        </section>
    )
}

export default CasePage
