from sqlalchemy import Column, Integer, MetaData, String, Table, Unicode, UnicodeText, select
from sqlalchemy.dialects.mssql import DATETIME2

from .constants import Statuses
from .models import LoadContext
from .utils import utc_now

_METADATA = MetaData()

LOG_TABLE = Table(
    "_mssql_client_log",
    _METADATA,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("started_at", DATETIME2, nullable=False),
    Column("finished_at", DATETIME2, nullable=True),
    Column("status", Unicode(20), nullable=False),
    Column("db_name", Unicode(255), nullable=False),
    Column("table_name", Unicode(255), nullable=False),
    Column("old_table_name", Unicode(255), nullable=True),
    Column("file_name", Unicode(255), nullable=False),
    Column("file_hash", String(32), nullable=True),
    Column("mode", Unicode(20), nullable=True),
    Column("row_count", Integer, nullable=False, default=0),
    Column("inserted_rows", Integer, nullable=False, default=0),
    Column("error_message", UnicodeText, nullable=True),
)


class LogService:
    """Ответственен за создание и обновление лог-таблицы."""

    def ensure(self, conn) -> None:
        LOG_TABLE.create(conn, checkfirst=True)

    def find_duplicate(self, conn, file_hash: str | None, db_name: str, table_name: str):
        if not file_hash:
            return None
        stmt = (
            select(
                LOG_TABLE.c.id,
                LOG_TABLE.c.db_name,
                LOG_TABLE.c.table_name,
                LOG_TABLE.c.mode,
                LOG_TABLE.c.row_count,
                LOG_TABLE.c.inserted_rows,
            )
            .where(
                LOG_TABLE.c.file_hash == file_hash,
                LOG_TABLE.c.db_name == db_name,
                LOG_TABLE.c.table_name == table_name,
                LOG_TABLE.c.status == Statuses.SUCCESS,
            )
            .order_by(LOG_TABLE.c.started_at.desc())
            .limit(1)
        )
        return conn.execute(stmt).first()

    def insert_start(self, conn, ctx: LoadContext) -> int:
        stmt = (
            LOG_TABLE.insert()
            .returning(LOG_TABLE.c.id)
            .values(
                started_at=utc_now(),
                finished_at=None,
                status=Statuses.STARTED,
                db_name=ctx.db_name,
                table_name=ctx.table_name,
                old_table_name=None,
                file_name=ctx.file_name,
                file_hash=ctx.file_hash,
                mode=None,
                row_count=0,
                inserted_rows=0,
                error_message=None,
            )
        )
        result = conn.execute(stmt)
        return int(result.scalar_one())

    def update(self, conn, log_id: int, fields: dict) -> None:
        stmt = LOG_TABLE.update().where(LOG_TABLE.c.id == log_id).values(**fields)
        conn.execute(stmt)
