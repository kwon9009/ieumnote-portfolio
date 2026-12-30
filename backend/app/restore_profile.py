"""백업 파일을 새 학교의 DB로 복원한다. profiles.restore_profile이 하위 프로세스로 실행한다.

    python -m app.restore_profile <백업.inbak> <새 ieumnote.db>

백업을 만든 DATA_KEY를 환경변수로 받는다. 키와 DB 내용은 출력하지 않는다.
"""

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
    print(
        f"복원했습니다: {target.name} ({opened.size / 2**20:.1f}MB, 마이그레이션 단계 {opened.meta.get('step') or '없음'})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
