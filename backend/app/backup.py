"""지금 백업하는 명령. 서버가 켜져 있어도 된다.

    python -m app.backup

성공하면 0, 실패하면 1로 끝난다. 배포 스크립트가 마이그레이션 전에 부른다.
"""

import os
import sys

from .check_encryption import command
from .core import backups
from .core.config import DATABASE_URL


def running_as_root() -> bool:
    """root로 실행했는지. root가 만든 백업은 서비스 계정이 읽거나 지우지 못한다."""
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
    print(f"백업, 대상 DB: {db_file}")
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
