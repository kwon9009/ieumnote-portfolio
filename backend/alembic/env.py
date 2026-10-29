# env.py : 파이썬 백엔드 코드와 실제 데이터베이스(PostgreSQL, MySQL 등) 사이를 연결

from logging.config import fileConfig

from sqlalchemy import engine_from_config, event
from sqlalchemy import pool

from alembic import context

from app import models  # noqa: F401 - 불러오기만 해도 models.py의 표들이 Base.metadata에 올라간다
from app.core.config import DATABASE_URL
from app.core.encrypted_types import EncryptedType
from app.database import Base

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# 이음노트: DB 주소는 alembic.ini에 적지 않고 앱 설정(DATABASE_URL)을 그대로 쓴다 - 앱과 Alembic이 늘 같은 DB를 보게
config.set_main_option("sqlalchemy.url", DATABASE_URL)

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
target_metadata = Base.metadata     # 이음노트: 모델(표 설계도). autogenerate가 이것과 실제 DB를 비교한다

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def compare_type(context, inspected_column, metadata_column, inspected_type, metadata_type):
    """이음노트: 암호 칸(F5-1b)의 DB 선언(VARCHAR · BOOLEAN · INTEGER · JSON)은 일부러 그대로 두었다 — 값은 늘 'enc:v1:' 글자이고
    SQLite는 선언과 상관없이 그대로 담는다(이행 e1f2a3b4c5d6). 이 칸들만 타입 비교(alembic check · autogenerate)에서 빼고,
    나머지 칸은 alembic의 원래 비교(None을 돌려주면 원래 비교로 간다)."""
    if isinstance(metadata_type, EncryptedType):
        return False
    return None


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,   # 이음노트: SQLite는 칸 바꾸기(ALTER)를 못 해서, 표를 새로 만들어 옮겨 담는 방식으로
        compare_type=compare_type,   # 이음노트: 암호 칸은 타입 비교에서 뺀다 (위 함수)
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        hide_parameters=True,   # 이음노트: 이행 중 오류 문장에도 학생 글을 싣지 않는다 (F5-1, app/database.py와 같다)
    )
    if connectable.dialect.name == "sqlite":
        @event.listens_for(connectable, "connect")
        def secure_delete(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA secure_delete=ON")  # 이음노트: 이행이 고친 줄의 옛 글자도 0으로 덮는다 (F5-1). 외래 키 검사는 켜지 않는다(표를 다시 만드는 이행이 깨진다)

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata,
            render_as_batch=True,   # 이음노트: SQLite는 칸 바꾸기(ALTER)를 못 해서, 표를 새로 만들어 옮겨 담는 방식으로
            compare_type=compare_type,   # 이음노트: 암호 칸은 타입 비교에서 뺀다 (위 함수)
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
