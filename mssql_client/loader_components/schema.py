import math
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Dict

import pandas as pd
from sqlalchemy import Column, Integer, MetaData, Numeric, Table, Unicode, UnicodeText, inspect, text
from sqlalchemy.dialects.mssql import DATETIME2
from sqlalchemy.engine import Dialect
from sqlalchemy.sql.sqltypes import TypeEngine

from .constants import HUGE_NUM_THRESHOLD, INT32_MAX, Modes
from .models import Schema
from .utils import build_old_table_name, compile_schema, copy_type, split_schema


class SchemaService:
    """Работа со схемой таблиц (проверка, сравнение, создание, переименование)."""

    def __init__(self, dialect: Dialect):
        self.dialect = dialect

    def table_exists(self, conn, table_name: str) -> bool:
        schema, name = split_schema(table_name)
        inspector = inspect(conn)
        return inspector.has_table(name, schema=schema)

    def get_db_schema(self, conn, table_name: str) -> Schema:
        schema_name, name = split_schema(table_name)
        inspector = inspect(conn)
        columns = inspector.get_columns(name, schema=schema_name)

        schema_map: Schema = {}
        for column in columns:
            col_name = column["name"]
            if col_name.lower() == "id":
                continue
            schema_map[col_name] = column["type"]
        return schema_map

    def decide_mode(self, excel_schema: Schema, db_schema: Schema) -> str:
        excel_keys = set(excel_schema)
        db_keys = set(db_schema)

        if not db_schema:
            return Modes.CREATE

        if excel_keys != db_keys:
            return Modes.RECREATE

        excel_compiled = compile_schema(excel_schema, self.dialect)
        db_compiled = compile_schema(db_schema, self.dialect)

        for column in excel_keys:
            if excel_compiled[column] != db_compiled[column]:
                return Modes.RECREATE

        return Modes.APPEND

    def create_table(self, conn, table_name: str, schema: Schema):
        schema_name, name = split_schema(table_name)
        columns = [Column("id", Integer, primary_key=True, autoincrement=True)]
        for column, type_ in schema.items():
            columns.append(Column(column, copy_type(type_), nullable=True))

        meta = MetaData()
        table = Table(name, meta, *columns, schema=schema_name)
        table.create(conn)
        return table

    def rename_table(self, conn, table_name: str, new_table_name: str) -> None:
        schema, name = split_schema(table_name)
        _, new_name = split_schema(new_table_name)
        full_name = f"[{schema}].[{name}]"
        stmt = text("EXEC sp_rename :full_name, :new_name")
        conn.execute(stmt, {"full_name": full_name, "new_name": new_name})

    def drop_table(self, conn, table_name: str) -> None:
        schema, name = split_schema(table_name)
        stmt = text(f"DROP TABLE [{schema}].[{name}]")
        conn.execute(stmt)

    def infer_schema(self, df: pd.DataFrame):
        schema: Schema = {}
        warnings: list[str] = []
        for column in df.columns:
            values = df[column].tolist()
            schema[column], warn = _infer_column_type(values)
            if warn:
                warnings.append(f"{column}: {warn}")
        return schema, warnings

    def build_old_table_name(self, table_name: str) -> str:
        return build_old_table_name(table_name)


def _infer_column_type(values: list[object], is_currency: bool = False) -> tuple[TypeEngine, str | None]:
    # Определяем тип по всем значениям столбца.
    non_null = [v for v in values if not _is_na(v)]
    if not non_null:
        return UnicodeText(), None

    has_text = False
    has_int = False
    has_decimal = False
    has_datetime = False
    has_other = False
    max_text_len = 0
    max_abs_int = 0
    max_abs_decimal = Decimal(0)

    for value in non_null:
        if _is_datetime(value):
            has_datetime = True
            continue

        if isinstance(value, bool):
            has_int = True
            max_abs_int = max(max_abs_int, 1)
            continue

        if isinstance(value, int):
            has_int = True
            max_abs_int = max(max_abs_int, abs(value))
            continue

        if isinstance(value, float):
            if not math.isfinite(value):
                has_other = True
                continue
            if value.is_integer():
                has_int = True
                max_abs_int = max(max_abs_int, abs(int(value)))
            else:
                has_decimal = True
                max_abs_decimal = max(max_abs_decimal, abs(Decimal(str(value))))
            continue

        if isinstance(value, Decimal):
            if value % 1 == 0:
                has_int = True
                max_abs_int = max(max_abs_int, abs(int(value)))
            else:
                has_decimal = True
                max_abs_decimal = max(max_abs_decimal, abs(value))
            continue

        text_value = str(value)
        has_text = True
        max_text_len = max(max_text_len, len(text_value))

    if has_text and (has_int or has_decimal or has_datetime or has_other):
        return UnicodeText(), None

    if has_datetime and not (has_text or has_decimal or has_other):
        return DATETIME2(), None

    if has_decimal:
        if max(max_abs_decimal, Decimal(max_abs_int)) > Decimal(HUGE_NUM_THRESHOLD):
            return UnicodeText(), "значения слишком велики для DECIMAL; сохранено как текст"
        if has_text or has_datetime or has_other:
            return UnicodeText(), None
        return Numeric(38, 4), None

    if has_int and not (has_text or has_decimal or has_datetime or has_other):
        if max_abs_int > HUGE_NUM_THRESHOLD:
            return UnicodeText(), "значения слишком велики для INT/DECIMAL; сохранено как текст"
        if max_abs_int > INT32_MAX:
            return Numeric(38, 0), None
        return Integer(), None

    if has_text and not (has_decimal or has_datetime or has_other or has_int):
        return (Unicode(255), None) if max_text_len < 255 else (UnicodeText(), None)

    return UnicodeText(), None


def _is_na(value: object) -> bool:
    try:
        return pd.isna(value)
    except TypeError:
        return False


def _is_datetime(value: object) -> bool:
    return isinstance(value, (datetime, date, pd.Timestamp))
