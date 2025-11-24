from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Tuple

from sqlalchemy.dialects.mssql import DATETIME2
from sqlalchemy.engine import Dialect
from sqlalchemy.sql.sqltypes import DateTime, Integer, Numeric, TypeEngine
from sqlalchemy.types import Unicode, UnicodeText


def utc_now() -> datetime:
    """UTC-время без tzinfo для записи в DATETIME2."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def split_schema(table_name: str) -> Tuple[str, str]:
    if "." in table_name:
        schema, name = table_name.split(".", 1)
        return schema.strip("[]"), name.strip("[]")
    return "dbo", table_name.strip("[]")


def build_old_table_name(table_name: str) -> str:
    timestamp = utc_now().strftime("%Y%m%d_%H%M%S")
    return f"{table_name}_old_{timestamp}"


def copy_type(type_: TypeEngine) -> TypeEngine:
    """Безопасно клонируем тип, не полагаясь на приватные методы."""
    if not isinstance(type_, TypeEngine):
        return UnicodeText()
    # Базово используем публичный copy(), который реализован у типов SQLAlchemy.
    try:
        return type_.copy()
    except Exception:
        pass

    if isinstance(type_, Numeric):
        return Numeric(precision=type_.precision, scale=type_.scale, asdecimal=type_.asdecimal)
    if isinstance(type_, Unicode):
        return Unicode(length=type_.length)
    if isinstance(type_, UnicodeText):
        return UnicodeText()
    if isinstance(type_, Integer):
        return Integer()
    if isinstance(type_, DateTime) or isinstance(type_, DATETIME2):
        return DateTime(timezone=getattr(type_, "timezone", False))

    try:
        return type_.__class__()
    except Exception:
        return UnicodeText()


def compile_schema(schema: Dict[str, TypeEngine], dialect: Dialect) -> Dict[str, str]:
    return {col: compile_type(tp, dialect) for col, tp in schema.items()}


def compile_type(tp: TypeEngine, dialect: Dialect) -> str:
    compiled = tp.compile(dialect=dialect)
    return str(compiled).upper().replace(" ", "")


def quantize_decimal(value: str | Decimal, scale: int) -> Decimal:
    quant = Decimal("1") if scale <= 0 else Decimal("1." + "0" * scale)
    return Decimal(str(value)).quantize(quant)
