r"""백업에서 되살리기 (F5-2c) — backend 폴더에서:

    .\.venv\Scripts\python.exe -m app.restore                             백업 목록 · 지금 DB 상태
    .\.venv\Scripts\python.exe -m app.restore "<백업 파일>"                 미리 보기 — 아무것도 바꾸지 않는다(서버를 켠 채로 해도 된다)
    .\.venv\Scripts\python.exe -m app.restore "<백업 파일>" --yes <확인>    복구 — 서버를 끈 채로. <확인>은 미리 보기 끝에 나온 4글자
    .\.venv\Scripts\python.exe -m app.restore --reindex                    색인만 상한 DB 고치기(복구하지 않고) — 서버를 끈 채로

미리 보기는 백업을 풀어 검사하고, 복구하면 학생마다 무엇이 없어지거나 백업 때 값으로 돌아가는지 보여 준다(내용은 찍지 않는다).
확인 글자는 그 목록과 지금 DB의 업무 기록으로 만든다 — 미리 보기 뒤에 무엇이든 바뀌었으면 --yes가 바꾸지 않고 미리 보기부터 다시 하라고 한다.
복구는 지금 DB를 '복구 전' 백업으로 남긴 뒤 바꿔 넣고, 되돌아간 것을 담당 상담사의 홈 메모 맨 앞에 남긴다. 끝나면 0, 멈추면 1, 쓰는 법이 틀리면 2.
미리 보기 · 복구 · 색인 고치기는 접속기록에 남긴다 — 누가는 이 PC의 OS 계정, 어디서는 SSH로 들어온 창이면 그 PC의 주소.
출력 줄은 윈도 기본 인코딩(cp949)에 있는 글자만 쓴다(학생 이름의 그 밖 글자는 '?') — 결과를 파일로 돌려도 멈추지 않게.
"""
import base64
import getpass
import hashlib
import logging
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from .backup import running_as_root
from .check_encryption import command
from .core import backups, restore_changes, restores, server_lock
from .core.clock import now_kst
from .core.config import APP_ENV, DATABASE_URL
from .core.request_context import clean_ip

KIND_LABEL = {"auto": "자동", "manual": "수동", "command": "명령", "pre-restore": "복구 전", restores.RAW_KIND: "상한 DB 보관(복구에 쓰지 않음)",
              backups.REINDEX_KIND: "색인 고치기 전 보관(복구에 쓰지 않음 · 14일 뒤 지움)"}
# 지금 DB와 견주지 못할 때의 까닭(4번 줄)
CURRENT_NOTE = {
    "missing": "지금 DB 파일이 없습니다. 대상 DB 경로가 서버가 쓰는 DB와 같은지 확인하세요(이 창에 남은 DATABASE_URL 등). 맞으면 복구가 새로 만듭니다.",
    "empty": "지금 DB가 비어 있습니다(표가 없음).",
    "unreadable": "지금 DB가 열리지 않습니다(DB 파일 앞부분이 상했거나 DB가 아닌 파일). 복구하면 지금 파일을 그대로 보관 파일로 봉해 두고 바꿉니다.",
    "busy": "다른 프로그램이 지금 DB를 쓰고 있어 읽지 못했습니다(DB 보기 프로그램 등).",
}
# 목록 첫머리의 지금 DB 상태 — 헤더의 'DB 이상'을 보고 온 담당자가 첫 명령에서 길을 안다
STATE_LINE = {
    "ok": "지금 DB: 이상 없음",
    "damaged": "지금 DB: 이상이 있습니다(DB 검사). 아래 백업 가운데 하나를 골라 미리 보기부터 하세요.",
    "other_key": "지금 DB: 이 DATA_KEY로 풀리지 않습니다. .env의 DATA_KEY를 바꾼 것이라면 복구가 아니라 예전 키를 되돌려 넣는 것이 먼저입니다.",
    "unreadable": "지금 DB: 열리지 않습니다(DB 파일 앞부분이 상했거나 DB가 아닌 파일). 아래 백업 가운데 하나를 골라 미리 보기부터 하세요.",
    "missing": "지금 DB: 파일이 없습니다. 대상 DB 경로가 서버가 쓰는 DB와 같은지 확인하세요(이 창에 남은 DATABASE_URL 등).",
    "empty": "지금 DB: 비어 있습니다(표가 없음).",
    "busy": "지금 DB: 다른 프로그램이 쓰고 있어 읽지 못했습니다(DB 보기 프로그램 등).",
}


def main(argv: list[str] | None = None, db_file: Path | None = None) -> int:
    """명령 진입점 — db_file을 주면 그 DB(테스트), 아니면 설정의 DATABASE_URL(서버와 같은 DB)"""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # 학생 이름의 cp949 밖 글자로 출력이 멈추지 않게
    server_log = logging.getLogger("uvicorn.error")   # backups가 남기는 서버 기록(경고) — 명령은 제 문장으로 알리니 출력 사이에 끼지 않게
    was = server_log.disabled
    server_log.disabled = True
    try:
        return _main(list(sys.argv[1:] if argv is None else argv), db_file)
    finally:
        server_log.disabled = was


def _main(args: list[str], db_file: Path | None) -> int:
    reindex = args == ["--reindex"]
    code = None
    yes = "--yes" in args
    if yes:
        at = args.index("--yes")
        code = args[at + 1] if at + 1 < len(args) else None
        args = args[:at] + args[at + 2:]
    if not reindex and (len(args) > 1 or (yes and (not args or not code or code.startswith("--"))) or any(arg.startswith("--") for arg in args)):
        print(usage())
        return 2
    if running_as_root():
        print("root로는 돌리지 않습니다. 만든 파일이 root 소유가 되면 서비스가 다루지 못합니다. 서비스 계정으로:")
        print(f"    {command('app.restore')}")
        return 1
    if db_file is None:
        db_file = backups.url_file(DATABASE_URL)
    if db_file is None:
        print("이 DB는 복구하지 않습니다(SQLite 파일이 아님).")
        return 1
    if reindex:
        result = fix_indexes(db_file)
    elif not args:
        result = show_list(db_file)
    else:
        result = restore(Path(args[0]), db_file, code.upper() if yes else None)
    for item in restores.leftovers(db_file):
        print(f'다른 복구 창이 남긴 임시 DB 사본(평문): "{item}". 다른 창에서 복구 미리 보기 · 복구가 돌고 있지 않으면 지우세요.')
    return result


def usage() -> str:
    return "\n".join(["쓰는 법" + (" (backend 폴더에서):" if APP_ENV != "demo" else ":"),
                      f"    {command('app.restore')}    백업 목록",
                      f"    {command(_args('<백업 파일>'))}    미리 보기(아무것도 바꾸지 않음)",
                      f"    {command(_args('<백업 파일>', code='<확인>'))}    복구(서버를 끈 채로: <확인>은 미리 보기 끝에 나온 4글자)",
                      f"    {command('app.restore --reindex')}    색인만 상한 DB 고치기(서버를 끈 채로)"])


def show_list(db_file: Path) -> int:
    """지금 DB 상태 한 줄과 이 DB의 백업 파일 — 새것부터, 따옴표 친 경로(그대로 붙여 쓴다)"""
    folder = backups.folder_for(db_file)
    print(f"백업 목록 · 대상 DB: {db_file}")
    _print_state(db_file)
    print(f"백업 폴더: {folder}")
    problem = restores.folder_note(folder)
    try:
        files = [] if problem else backups.listing(folder, db_file.stem)
    except backups.BackupError:
        problem = f"백업 폴더를 열어 볼 수 없습니다(권한): {folder}"
    if problem:
        print(problem)
        return 1
    if not files:
        print(f"이 DB 이름({db_file.stem})의 백업이 없습니다. 다른 곳(USB 등)에 둔 백업이면 그 파일의 경로를 그대로 쓰세요.")
    for item in files:
        label = KIND_LABEL.get(item.made_by, "?") if item.mine else "다른 키(이 키로 열 수 없음)"
        print(f'  {item.at:%Y-%m-%d %H:%M:%S} · {label} · {_size_of(item.path)}  "{item.path}"')
    kept = [item for item in files if item.kind == "복구전" and item.made_by != backups.REINDEX_KIND]
    if kept:
        oldest = min(item.at for item in kept)
        print(f"복구 전 · 보관 파일 {len(kept)}개(가장 오래된 것 {oldest:%Y-%m-%d}, {(now_kst() - oldest).days}일 전). 앱이 지우지 않습니다. "
              "되돌릴 일이 없고 사라진 기록을 다 옮겼으면 학교 절차대로 지우세요.")
    print("미리 보기(아무것도 바꾸지 않습니다): 고른 파일의 경로를 따옴표째 붙여서")
    print(f"    {command(_args('<백업 파일>'))}")
    newest = next((item for item in files if item.kind == "백업" and item.mine), None)
    if newest is not None:
        print("가장 새 백업이면:")
        print(f"    {command(_args(newest.path))}")
    return 0


def _print_state(db_file: Path) -> None:
    try:
        cur = restores.current(db_file)
    except restores.RestoreError as error:
        print(f"지금 DB: {error}")
        return
    try:
        if _reindexable(cur):
            print("지금 DB: 색인만 상했습니다. 복구하지 말고 먼저 서버를 끈 채 색인을 다시 만드세요(백업 뒤의 기록을 잃지 않습니다):")
            print(f"    {command('app.restore --reindex')}")
        else:
            print(STATE_LINE[cur.state])
    finally:
        if cur.db is not None:
            cur.db.close()


def restore(path: Path, db_file: Path, code: str | None) -> int:
    """미리 보기(code 없음) · 복구(code = 미리 보기의 확인 글자)"""
    yes = code is not None
    print(f"{'복구' if yes else '복구 미리 보기'} · 대상 DB: {db_file}")
    print(f'백업 파일: "{path}"')
    lock = None
    if yes:
        try:
            lock = server_lock.hold(db_file, role="복구")   # 켜진 서버 밑에서 DB를 바꾸지 않게 · 복구하는 동안 서버가 뜨지 않게
        except server_lock.Held as held:
            print(f"서버가 켜져 있거나 다른 복구가 도는 중입니다{_who(held.who)}. {_stop_hint(held.who)}")
            return 1
        if lock is None:
            print(_lock_note(db_file))
            return 1
    try:
        return _run(path, db_file, code)
    except restores.RestoreError as error:
        print(str(error))
        return 1
    finally:
        server_lock.release(lock)
        for item in restores.left_behind:
            print(f'평문 임시 파일을 지우지 못했습니다. 서버를 끈 채 직접 지우세요: "{item}"')
        restores.left_behind.clear()


def _run(path: Path, db_file: Path, code: str | None) -> int:
    restores.remove_stale(db_file)   # 죽은 복구가 남긴 임시 파일(한 시간 넘은 것)
    opened = restores.open_backup(path)
    cur = None
    try:
        meta = opened.meta
        print(f"1 백업 풀기 · 검사: 이상 없음 ({_made(meta)} · {KIND_LABEL.get(meta.get('kind'), '?')} · {_size(opened.size)})")
        if meta.get("db") and meta["db"] != db_file.name:
            print(f"  이 백업은 다른 DB({meta['db']})에서 만든 것입니다. 고른 파일이 맞는지 확인하세요.")
        head, step_line = restores.bring_to_head(opened, db_file)
        print(f"2 이행 단계: {step_line}")
        good, problems = restores.value_problems(opened.db)
        if problems:
            raise restores.RestoreError(f"백업 안의 값 가운데 이 키로 풀 수 없는 것이 있습니다({', '.join(problems)}). 다른 백업을 고르세요.")
        print(f"3 학생 기록 칸: 값 {good:,}개 모두 이 키로 풀림")
        cur = restores.current(db_file)
        changes = restore_changes.describe(cur.db, opened.db, now_kst().date()) if cur.db is not None else None
        shown = _print_changes(cur, changes, meta)
        expected = confirm_code(path, shown, restore_changes.fingerprint(cur.db))
        if code is None:
            return _preview_end(path, db_file, cur, opened, changes, expected)
        if code != expected:
            if cur.state == "ok":   # 학생 목록을 찍었다 — 미리 보기처럼 남긴다
                backups.audit(db_file, "restore_check", _detail(f"{path.name} · 확인 글자 다름"), ip=_from())
            print("미리 보기 뒤에 새로 생기거나 바뀐 기록이 있거나, 확인 글자가 다릅니다. 지금 DB는 그대로입니다.")
            print("서버를 다시 켜고, 위 학생의 담당 상담사가 사라질 기록을 인쇄하거나 옮겨 적은 뒤 미리 보기부터 다시 하세요:")
            print(f"    {command(_args(path))}")
            return 1
        return _replace(path, db_file, cur, opened, head, changes)
    finally:
        opened.db.close()
        if cur is not None and cur.db is not None:
            cur.db.close()


def _print_changes(cur: restores.Current, changes: restore_changes.Changes | None, meta: dict) -> list[str]:
    """4 복구하면 바뀌는 것 — 학생마다 한 줄(놓칠 학생 막기). 찍은 줄을 돌려준다(확인 글자를 만든다)"""
    if changes is None:
        lines = [f"4 복구하면 바뀌는 것: 견주지 못했습니다. {CURRENT_NOTE[cur.state]}"]
    elif changes.empty:
        lines = ["4 복구하면 바뀌는 것: 없음(이 백업 뒤에 생기거나 바뀐 기록이 없습니다)"]
    else:
        lines = ["4 복구하면 바뀌는 것(이 백업 뒤에 생기거나 바뀐 기록은 복구하면 없어지거나 백업 때 값으로 돌아갑니다. 화살표는 '지금 → 복구 뒤'):"]
        lines += changes.lines()
    if cur.state == "damaged":
        lines.append(f"  지금 DB에 이상이 있습니다(DB 검사). 그동안 새 백업이 만들어지지 않았을 수 있어, 복구하면 이 백업({_made(meta)}) 뒤의 기록은 없어집니다.")
        if _reindexable(cur):
            lines.append("  지금 DB는 색인만 상했습니다. 복구하지 않고 색인을 다시 만들면 백업 뒤의 기록을 잃지 않습니다(맨 아래 명령).")
    if cur.state == "other_key":
        lines.append("  지금 DB가 이 DATA_KEY로 풀리지 않습니다. .env의 DATA_KEY를 바꾼 것이라면 복구가 아니라 예전 키를 되돌려 넣는 것이 먼저입니다(복구는 하지 않습니다).")
    for line in lines:
        print(line)
    return lines


def _preview_end(path: Path, db_file: Path, cur: restores.Current, opened: restores.Opened,
                 changes: restore_changes.Changes | None, code: str) -> int:
    if cur.db is not None and cur.state != "other_key":
        moved = restores.carry_audit(cur.db, opened.db)   # 옮길 줄 수만 센다 — 이 메모리 사본은 버린다
        if moved is not None:
            print(f"  접속기록 {moved}줄은 지우지 않고 '복구 전 기록'으로 옮겨 붙입니다.")
    if cur.state == "ok":
        backups.audit(db_file, "restore_check", _detail(f"{path.name} · 미리 보기"), ip=_from())   # 백업 속 학생 기록을 열어 본 것 — 열람처럼 남긴다
    print("미리 보기만 했습니다(지금 DB는 그대로).")
    if cur.state in ("other_key", "busy"):
        print("이 상태에서는 복구하지 않습니다. 위 까닭을 해결한 뒤 미리 보기부터 다시 하세요.")
        return 0
    problem = restores.folder_note(backups.folder_for(db_file))
    if problem:   # 복구 전 백업을 남길 곳이 없으면 --yes가 멈춘다 — 서버를 끄기 전에 안다
        print(problem)
        print("복구 전 백업을 둘 폴더에 문제가 있어 지금은 복구할 수 없습니다. 해결한 뒤 미리 보기부터 다시 하세요.")
        return 1
    if not restores.undoable(cur):
        print("이 복구는 되돌릴 수 없습니다(지금 DB는 바이트 그대로 봉한 보관 파일로만 남고, 그 파일은 복구에 쓰지 않습니다).")
    if changes is not None and changes.lost:
        print("복구하기 전에 위 학생의 담당 상담사가 사라질 일지 · 기록을 화면에서 인쇄하거나 옮겨 적으세요"
              "(복구하면 없어지고, 복구 전 백업에서 하나만 꺼내 볼 수는 없습니다). 복구한 뒤엔 담당 상담사의 홈 메모 맨 위에 학생마다 한 줄씩 남습니다.")
    if _reindexable(cur):
        print("색인 다시 만들기가 실패했을 때만 복구하세요. 그때는 " + _before_yes())
        print(f"    {command(_args(path, code=code))}")
        print("복구하지 말고 먼저 서버를 끈 채 색인을 다시 만드세요(백업 뒤의 기록을 잃지 않습니다):")
        print(f"    {command('app.restore --reindex')}")
        return 0
    print("복구하려면 " + _before_yes())
    print(f"    {command(_args(path, code=code))}")
    return 0


def _replace(path: Path, db_file: Path, cur: restores.Current, opened: restores.Opened, head: str,
             changes: restore_changes.Changes | None) -> int:
    if cur.state == "busy":
        raise restores.RestoreError("다른 프로그램이 지금 DB를 쓰고 있습니다(DB 보기 프로그램 등). 닫고 같은 명령을 다시 하세요. 지금 DB는 그대로입니다.")
    if cur.state == "other_key":
        raise restores.RestoreError("지금 DB가 이 DATA_KEY로 열리지 않습니다. 대개 DB가 아니라 .env의 DATA_KEY가 바뀐 경우입니다. "
                                    "예전 키를 되돌려 넣으면 복구하지 않아도 열립니다. 지금 DB는 그대로입니다.")
    when = now_kst()   # 이 복구의 시각 — 복구 전 파일의 만든 시각이자 홈 메모 머리의 시각
    saved, undoable = restores.seal_before(cur, db_file, when)
    if saved is None:
        print("5 복구 전 백업: 없음(지금 DB가 없거나 비어 있음)")
    elif undoable:
        print(f'5 복구 전 백업{"(색인을 다시 만든 사본)" if cur.state == "damaged" else ""}: "{saved}"')
    else:
        print(f'5 지금 DB를 그대로 봉한 보관 파일(복구에는 쓰지 않음): "{saved}"')
    try:
        readable = cur.db is not None
        moved = restores.carry_audit(cur.db, opened.db) if readable else None
        acks = restores.keep_acks(cur.db, opened.db) if readable else None
        memos = restores.keep_memos(cur.db, opened.db, _undo_head(opened.meta)) if readable else None
        restores.keep_sequences(cur.db, opened.db, unknown=cur.state == "unreadable")
        left = restores.leave_memos(opened.db, changes, when, _made(opened.meta)) if changes is not None else {}
        _print_carried(cur, moved, acks, memos)
        _print_left(opened.db, left)
        carried = f"접속기록 {moved}줄 옮김" if moved is not None else "접속기록 옮기지 못함"
        restores.note_restore(opened.db, _detail(f"{path.name} · {carried} · 복구 전: {saved.name if saved else '없음'}"), _from())
        if cur.state in ("ok", "damaged", "empty") and not cur.sides:
            try:
                restores.swap_in_place(opened.db, db_file)
            except sqlite3.DatabaseError:
                if cur.state != "damaged":
                    raise
                restores.swap_new(opened.db, db_file, cur.sides)   # 상한 페이지 위에 쓰지 못하면 새 파일로(지금 DB는 이미 남겼다)
        else:
            restores.swap_new(opened.db, db_file, cur.sides)
    except restores.Untouched:
        if not restores.unchanged(cur, db_file):   # 멈췄다는데 지금 DB가 그 전과 다르다 — 백업 뒤 기록의 하나뿐인 사본을 지우지 않는다
            raise restores.RestoreError(f'바꿔 넣다 멈췄는데 지금 DB가 그 전과 다릅니다. 복구 전 백업은 남겨 두었습니다: "{saved}". '
                                        "미리 보기부터 다시 하세요.") from None
        _drop(saved)   # 바꾸기 전에 멈췄다 — 지금 DB가 그대로이니 방금 만든 복구 전 파일은 쌓아 두지 않는다
        raise
    try:
        restores.check_restored(db_file, head)
    except restores.RestoreError as error:
        print(str(error))
        _print_undo(saved if undoable else None)
        return 1
    print("8 바꿔 넣기 · 다시 검사: 이상 없음")
    print("복구했습니다. 이어서:")
    print(f"  1) {_start_server()}")
    print("  2) 복구 전에 열어 둔 이음노트 화면(다른 PC도)은 저장되지 않고 헤더에 '처음 화면으로'가 뜹니다. 쓰던 글은 복사해 두고 누르라고 알립니다.")
    print("  3) 검사 모드 탭은 '종료는 선생님만 할 수 있어요'로 끝내고, 사라진 검사는 다시 실시합니다.")
    if left:
        print(f"  4) 상담사는 홈 메모 맨 위의 '복구({when:%m-%d %H:%M})…' 줄을 보고 다시 맞춘 뒤 체크하고, '관리' 창에서 '지금 백업'을 누릅니다.")
    else:
        print("  4) '관리' 창에서 '지금 백업'을 누릅니다.")
    _print_undo(saved if undoable else None)
    if saved is not None and not undoable:
        print("이번 복구는 되돌릴 수 없습니다(지금 DB는 보관 파일로만 남겼습니다).")
    return 0


def _print_carried(cur: restores.Current, moved: int | None, acks: int | None, memos: tuple[int, int, int] | None) -> None:
    """6 사람이 한 일(접속기록 · 알림 확인 · 홈 메모)을 옮긴 결과 — 옮기지 못한 것은 그렇다고"""
    if moved is not None:
        print(f"6 접속기록: 백업 뒤 {moved}줄을 '복구 전 기록'으로 옮겨 붙임" + (f" · 백업 뒤에 누른 알림 확인 {acks}건은 그대로" if acks else ""))
    elif cur.state in ("missing", "empty"):
        print("6 접속기록: 옮길 것 없음(지금 DB가 없거나 비어 있음)")
    else:
        print("6 접속기록: 지금 DB에서 읽지 못해 옮기지 못함(보관 파일에 남음)")
    if memos is None:
        if cur.state not in ("missing", "empty"):
            print("  홈 메모: 지금 DB에서 읽지 못해 옮기지 못함(보관 파일에만 남음). 백업 뒤에 적은 할 일은 다시 적으세요.")
        return
    kept, lost, skipped = memos
    notes = [f"백업 뒤에 쓰거나 고친 메모 {kept}줄은 그대로" if kept else "백업 뒤에 쓰거나 고친 메모 없음"]
    if skipped:
        notes.append(f"되돌리기라 앞선 복구가 남긴 메모 {skipped}줄은 옮기지 않음")
    if lost:
        notes.append(f"복구한 DB에 없는 계정의 메모 {lost}줄은 옮기지 못함(보관 파일에만 남음)")
    print("  홈 메모: " + " · ".join(notes))


def _print_left(db: sqlite3.Connection, left: dict[int, int]) -> None:
    """7 학생마다 되돌아간 것을 남긴 홈 메모 — 상담사별 줄 수(담당자가 누구에게 전할지 안다)"""
    if not left:
        print("7 상담사 홈 메모: 없음")
        return
    names = dict(db.execute("SELECT id, name FROM counselors"))
    print("7 상담사 홈 메모(안 한 메모 맨 위): " + " · ".join(f"{names.get(owner, owner)} {count}줄" for owner, count in sorted(left.items())))


def fix_indexes(db_file: Path) -> int:
    """색인만 상한 DB를 복구하지 않고 고친다 — 서버 잠금 → 지금 DB를 그대로 보관 파일로(14일 뒤 지움) → 색인 다시 만들기 → 다시 검사"""
    print(f"색인 다시 만들기 · 대상 DB: {db_file}")
    if not db_file.exists():   # 잠금 파일을 만들기 전에 — 엉뚱한 폴더에 잠금 파일이 생기지 않게
        print(STATE_LINE["missing"])
        return 1
    try:
        lock = server_lock.hold(db_file, role="색인 다시 만들기")
    except server_lock.Held as held:
        print(f"서버가 켜져 있거나 다른 복구가 도는 중입니다{_who(held.who)}. {_stop_hint(held.who)}")
        return 1
    if lock is None:
        print(_lock_note(db_file))
        return 1
    cur = None
    try:
        cur = restores.current(db_file)
        if cur.state == "ok":
            print("지금 DB에 이상이 없습니다. 고칠 것이 없습니다.")
            return 0
        if not _reindexable(cur):
            print(_not_reindexable(cur))
            return 1
        saved = restores.seal_reindex(cur.data, db_file)
        print(f'1 지금 DB를 그대로 봉한 보관 파일(14일 뒤 지움): "{saved}"')
        try:
            restores.reindex_file(db_file)
        except restores.RestoreError:
            _drop(saved)   # 지금 DB는 그대로 — 보관 파일은 필요 없다
            raise
        restores.check_restored(db_file, None)
        backups.audit(db_file, "reindex_db", _detail(f"색인 다시 만듦 · 보관: {saved.name}"), ip=_from())
        print("2 색인 다시 만들기 · 다시 검사: 이상 없음")
        print(f"고쳤습니다. 백업 뒤의 기록은 그대로입니다. {_start_server()}")
        return 0
    except restores.RestoreError as error:
        print(str(error))
        return 1
    finally:
        if cur is not None and cur.db is not None:
            cur.db.close()
        server_lock.release(lock)


def _reindexable(cur: restores.Current) -> bool:
    """색인만 상했고 옆에 쓰다 만 파일이 없다 — 복구하지 않고 색인을 다시 만들어 고칠 수 있다"""
    return cur.index_only and not cur.sides


def _not_reindexable(cur: restores.Current) -> str:
    restore_hint = f"백업으로 복구하세요. 백업 목록:\n    {command('app.restore')}"
    if cur.state in ("missing", "empty", "busy"):
        return {"missing": STATE_LINE["missing"], "empty": "지금 DB가 비어 있습니다(표가 없음). 고칠 색인이 없습니다.",
                "busy": "다른 프로그램이 지금 DB를 쓰고 있어 읽지 못했습니다(DB 보기 프로그램 등). 닫고 같은 명령을 다시 하세요."}[cur.state]
    if cur.state == "other_key":
        return ("지금 DB가 이 DATA_KEY로 풀리지 않습니다. 대개 DB가 아니라 .env의 DATA_KEY가 바뀐 경우입니다. "
                "예전 키를 되돌려 넣으면 고치지 않아도 열립니다.")
    if cur.state == "unreadable":
        return f"지금 DB가 열리지 않습니다(DB 파일 앞부분이 상했거나 DB가 아닌 파일). 색인을 다시 만들어 고칠 수 없습니다. {restore_hint}"
    if cur.index_only:
        return f"DB 옆에 쓰다 만 파일(-journal 등)이 남아 있어 색인만 다시 만들 수 없습니다. {restore_hint}"
    return f"색인만 상한 것이 아니어서 색인을 다시 만들어 고칠 수 없습니다. {restore_hint}"


def confirm_code(path: Path, lines: list[str], records: str) -> str:
    """미리 보기의 확인 글자 4자리 — 백업 파일 이름 · '복구하면 바뀌는 것' 줄 · 지금 DB의 업무 기록 해시(restore_changes.fingerprint)로 만든다
    (접속기록 · 메모는 넣지 않는다: 미리 보기가 한 줄 남기고, 메모는 옮겨 붙인다). 헷갈리는 글자(0 · 1 · 8 · 9)가 없는 32글자"""
    digest = hashlib.sha256("\n".join([path.name, *lines, records]).encode("utf-8")).digest()
    return base64.b32encode(digest).decode("ascii")[:4]


def _undo_head(meta: dict) -> str | None:
    """되돌리기(복구 전 파일로 다시 복구)면 그 파일을 만든 복구가 남긴 홈 메모의 머리 — 기록이 돌아오므로 그 메모는 옮기지 않는다"""
    if meta.get("kind") != "pre-restore":
        return None
    try:
        return f"복구({datetime.fromisoformat(str(meta.get('made'))):%m-%d %H:%M})"
    except ValueError:
        return None


def _drop(saved: Path | None) -> None:
    if saved is not None:
        try:
            saved.unlink()
        except OSError:
            pass   # 지우지 못해도 암호문 파일이다 — 목록에 '복구 전'으로 보인다


def _print_undo(saved: Path | None) -> None:
    if saved is not None:
        print("되돌리려면 먼저 미리 보기(서버를 켠 채로 해도 됩니다):")
        print(f"    {command(_args(saved))}")


def _before_yes() -> str:
    if APP_ENV == "demo":
        return "서버에서 systemctl stop ieumnote 뒤(systemctl is-active ieumnote가 inactive인지 확인):"
    return "서버를 끄고(서버 창에서 Ctrl+C) backend 폴더에서:"


def _start_server() -> str:
    return "서버를 켭니다: systemctl start ieumnote" if APP_ENV == "demo" else "서버를 켭니다(서버 창에서 평소처럼)."


def _lock_note(db_file: Path) -> str:
    return (f'서버 잠금 파일을 열 수 없어 바꾸지 않았습니다(권한 · 읽기 전용 · 다른 계정의 파일): "{server_lock.lock_file(db_file)}". '
            "서버를 끈 채 이 파일을 지우고 같은 명령을 다시 하세요.")


def _who(holder: str) -> str:
    return f"({holder})" if holder else ""


def _stop_hint(holder: str) -> str:
    if APP_ENV == "demo":
        return "systemctl stop ieumnote 뒤(systemctl is-active ieumnote가 inactive인지 확인) 같은 명령을 다시 하세요."
    watcher = re.search(r"감시 PID (\d+)", holder)   # uvicorn --reload: 감시 프로세스가 포트를 쥔다 — 그 아래까지 함께 끈다
    pid = re.search(r"PID (\d+)", holder)
    if watcher:
        more = f" 서버 창을 찾을 수 없으면 PowerShell에서: taskkill /PID {watcher[1]} /T /F"
    elif pid:
        more = f" 서버 창을 찾을 수 없으면 PowerShell에서: Stop-Process -Id {pid[1]}"
    else:
        more = ""
    return f"서버 창에서 Ctrl+C로 끈 뒤 같은 명령을 다시 하세요.{more}"


def _detail(what: str) -> str:
    """접속기록 덧붙임 — 명령 · 누가(이 PC의 OS 계정) · 무엇"""
    return f"명령 · {_user()} · {what}"


def _user() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError):
        return "?"


def _from() -> str | None:
    """SSH로 들어온 창이면 그 PC의 주소(접속기록의 어디서) — 아니면 비움"""
    parts = os.environ.get("SSH_CONNECTION", "").split()
    return clean_ip(parts[0]) if parts else None


def _args(path, code: str | None = None) -> str:
    return f'app.restore "{path}"' + (f" --yes {code}" if code else "")


def _made(meta: dict) -> str:
    try:
        return f"{datetime.fromisoformat(str(meta.get('made'))):%Y-%m-%d %H:%M}"
    except ValueError:
        return "?"


def _size(count: int) -> str:
    return f"{count / 1048576:.1f}MB"


def _size_of(path: Path) -> str:
    try:
        return _size(path.stat().st_size)
    except OSError:
        return "?"


if __name__ == "__main__":
    sys.exit(main())
