"""상담사 계정 명령.

    python -m app.counselor add --email a@school.kr --name 김서연 --role admin
    python -m app.counselor list
    python -m app.counselor reset --email a@school.kr

다른 프로세스가 명령줄을 볼 수 있어서 비밀번호는 인자로 받지 않고 입력받는다.
--password-env로 환경변수의 이름을 주면 그 값을 쓴다.
"""

import argparse
import getpass
import os
import re
import sys

from .core.keywrap import stored_for
from .core.security import hash_password
from .models import AuditLog, Counselor

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
ROLES = ("counselor", "admin")


def read_password(env_name: str | None, *, confirm: bool) -> str:
    """비밀번호를 환경변수나 키보드로 받는다. 8자보다 짧으면 거절한다."""
    if env_name:
        password = os.environ.get(env_name, "")
        if not password:
            raise SystemExit(f"환경변수 {env_name}에 비밀번호가 없습니다.")
    else:
        password = getpass.getpass("비밀번호: ")
        if confirm and getpass.getpass("비밀번호 확인: ") != password:
            raise SystemExit("두 비밀번호가 다릅니다.")
    if len(password) < MIN_PASSWORD:
        raise SystemExit(f"비밀번호는 {MIN_PASSWORD}자 이상이어야 합니다.")
    return password


def add(db, email: str, name: str, role: str, password: str) -> Counselor:
    email = email.strip().lower()
    if not EMAIL.match(email):
        raise SystemExit("이메일 모양이 아닙니다.")
    if not name.strip() or len(name.strip()) > 50:
        raise SystemExit("이름은 1~50자입니다.")
    if role not in ROLES:
        raise SystemExit("역할은 counselor 또는 admin입니다.")
    if db.query(Counselor).filter(Counselor.email == email).first() is not None:
        raise SystemExit(f"이미 있는 이메일입니다: {email}")
    counselor = Counselor(
        email=email, name=name.strip(), role=role, password_hash=hash_password(password), key_wrap=stored_for(password)
    )
    db.add(counselor)
    db.flush()
    db.add(
        AuditLog(
            counselor_id=None, action="create_counselor", target_type="counselor", target_id=counselor.id, detail="cli"
        )
    )
    db.commit()
    return counselor


def reset(db, email: str, password: str) -> Counselor:
    counselor = db.query(Counselor).filter(Counselor.email == email.strip().lower()).first()
    if counselor is None:
        raise SystemExit(f"없는 이메일입니다: {email}")
    counselor.password_hash = hash_password(password)
    counselor.key_wrap = stored_for(password)
    db.add(
        AuditLog(
            counselor_id=None, action="reset_password", target_type="counselor", target_id=counselor.id, detail="cli"
        )
    )
    db.commit()
    return counselor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.counselor", description="상담사 계정 만들기, 목록, 비밀번호 바꾸기"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    adding = commands.add_parser("add", help="계정 만들기")
    adding.add_argument("--email", required=True)
    adding.add_argument("--name", required=True)
    adding.add_argument("--role", default="counselor", choices=ROLES)
    adding.add_argument("--password-env", help="비밀번호가 든 환경변수 이름(없으면 화면에서 묻는다)")
    commands.add_parser("list", help="계정 목록")
    resetting = commands.add_parser("reset", help="비밀번호 바꾸기")
    resetting.add_argument("--email", required=True)
    resetting.add_argument("--password-env")
    args = parser.parse_args(argv)

    from .database import SessionLocal

    with SessionLocal() as db:
        if args.command == "list":
            rows = db.query(Counselor).order_by(Counselor.id).all()
            for row in rows:
                print(f"{row.id}\t{row.email}\t{row.name}\t{row.role}")
            print(f"{len(rows)}명")
            return 0
        if args.command == "add":
            password = read_password(args.password_env, confirm=True)
            counselor = add(db, args.email, args.name, args.role, password)
            print(f"만들었습니다: {counselor.email} ({counselor.name}, {counselor.role})")
            return 0
        password = read_password(args.password_env, confirm=True)
        counselor = reset(db, args.email, password)
        print(f"비밀번호를 바꿨습니다: {counselor.email}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
