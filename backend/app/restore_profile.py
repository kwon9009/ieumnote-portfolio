"""백업 파일 → 새 학교의 DB 파일 (F16-c) — 백업을 만든 열쇠(환경변수 DATA_KEY)로 돈다. 학교 설정 '백업에서 가져오기'가 하위 프로세스로 부른다(profiles.restore_profile).

    python -m app.restore_profile <백업.inbak> <새 ieumnote.db>

형식 · 키 · 손상 · DB 검사는 core/restores.open_backup이 본다. 쓴 뒤엔 alembic upgrade head · check_encryption을 부르는 쪽이 이어서 한다.
키 · DB 내용은 어떤 출력에도 싣지 않는다."""
import sys
from pathlib import Path

from .core import restores


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("쓰는 법: python -m app.restore_profile <백업.inbak> <새 ieumnote.db>")
        return 2
    source, target = Path(argv[1]), Path(argv[2])
    if target.exists():
        print("이미 DB 파일이 있습니다:", target)
        return 3
    try:
        opened = restores.open_backup(source)
    except restores.RestoreError as error:
        print(str(error))
        return 1
    try:
        restores.write_db(opened.db, target)
    finally:
        opened.db.close()
    print(f"복원했습니다: {target.name} ({opened.size / 2**20:.1f}MB, 이행 단계 {opened.meta.get('step') or '없음'})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
