r"""지금 백업 명령 (F5-2a) — 서버를 켠 채로 돌려도 된다(온라인 백업). 시연 서버의 update.sh가 이행 전에 부른다.

    backend 폴더에서:  .\.venv\Scripts\python.exe -m app.backup

끝나면 0, 백업하지 못하면 1(까닭 한 줄). 출력 줄은 윈도 기본 인코딩(cp949)에 있는 글자만 쓴다(결과를 파일로 돌려도 멈추지 않게).
"""
import os
import sys

from .check_encryption import command
from .core import backups
from .core.config import DATABASE_URL


def running_as_root() -> bool:
    """리눅스의 root — 만든 백업 · 폴더가 root 소유가 되면 서비스 계정이 읽거나 지우지 못한다"""
    return hasattr(os, "geteuid") and os.geteuid() == 0


def main() -> int:
    if running_as_root():
        print("root로는 돌리지 않습니다. 만든 백업이 root 소유가 되면 서비스가 다루지 못합니다. 서비스 계정으로:")
        print(f"    {command('app.backup')}")
        return 1
    db_file = backups.url_file(DATABASE_URL)
    if db_file is None:
        print("이 DB는 백업하지 않습니다(SQLite 파일이 아님).")
        return 1
    print(f"백업 · 대상 DB: {db_file}")
    try:
        made = backups.run(db_file, "command")
    except backups.BackupError as error:
        print(f"백업하지 못했습니다: {error.message}")
        return 1
    if made is None:
        print("백업할 것이 없습니다(표가 없는 새 DB).")
        return 0
    print(f"백업했습니다: {made}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
