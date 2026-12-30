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

# DB 주소는 alembic.ini에 적지 않고 앱의 설정(DATABASE_URL)을 쓴다
config.set_main_option("sqlalchemy.url", DATABASE_URL)

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def compare_type(context, inspected_column, metadata_column, inspected_type, metadata_type):
    """암호화 칸은 타입 비교에서 뺀다.

    값은 암호문(문자열)이지만 DB의 타입은 원래대로(BOOLEAN, INTEGER, JSON) 두었다.
    None을 돌려주면 Alembic의 기본 비교를 쓴다.
    """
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
        render_as_batch=True,  # SQLite는 ALTER로 칸을 바꿀 수 없어 테이블을 다시 만든다
        compare_type=compare_type,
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
        hide_parameters=True,  # 오류 문구에 학생 기록이 나오지 않게 한다
    )
    if connectable.dialect.name == "sqlite":
        @event.listens_for(connectable, "connect")
        def secure_delete(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA secure_delete=ON")  # 고친 줄의 이전 값도 파일에서 지운다

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=compare_type,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
