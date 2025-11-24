from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import List

import pandas as pd
from sqlalchemy import MetaData, Table
from sqlalchemy.dialects.mssql import DATETIME2
from sqlalchemy.sql.sqltypes import DateTime, Integer, Numeric, TypeEngine
from .models import Batch
from .utils import quantize_decimal, split_schema


class DataService:
    """Вставка данных партиями в целевую таблицу."""

    def __init__(self, engine):
        self.engine = engine

    def insert_dataframe(self, table_name: str, df: pd.DataFrame, batch_size: int = 500, conn=None, table: Table | None = None) -> int:
        """Вставка DataFrame партиями, опционально в переданное подключение/таблицу."""
        close_conn = False
        if conn is None:
            conn = self.engine.begin()
            close_conn = True

        try:
            if table is None:
                schema_name, name = split_schema(table_name)
                meta = MetaData()
                table = Table(name, meta, schema=schema_name, autoload_with=self.engine)

            type_map = {col.name: col.type for col in table.columns if col.name.lower() != "id"}
            insertable_columns = [col for col in table.columns if col.name.lower() != "id"]

            records = df.to_dict(orient="records")
            batches: List[Batch] = [records[i : i + batch_size] for i in range(0, len(records), batch_size)]

            total_inserted = 0
            for batch_idx, batch in enumerate(batches):
                params = []
                for row in batch:
                    row_params = {}
                    for col in insertable_columns:
                        sql_type = type_map[col.name]
                        value = row.get(col.name)
                        row_params[col.name] = _normalize_value(value, sql_type)
                    params.append(row_params)

                try:
                    conn.execute(table.insert(), params)
                    total_inserted += len(batch)
                except Exception as exc:  # noqa: BLE001
                    failing = _find_failing_row(conn, table, params, batch_idx * batch_size)
                    raise RuntimeError(f"Batch insert failed: {exc}; {failing}") from exc

            return total_inserted
        finally:
            if close_conn:
                conn.commit()


def _normalize_value(value: object, sql_type: TypeEngine):
    if pd.isna(value):
        return None

    if isinstance(sql_type, Integer):
        try:
            return int(value)
        except (ValueError, TypeError):
            return None

    if isinstance(sql_type, DateTime) or isinstance(sql_type, DATETIME2):
        if isinstance(value, pd.Timestamp):
            value = value.to_pydatetime()
        if isinstance(value, datetime):
            if value.tzinfo is not None:
                return value.astimezone(timezone.utc).replace(tzinfo=None)
            return value
        if isinstance(value, date):
            return datetime.combine(value, datetime.min.time())
        return None

    if isinstance(sql_type, Numeric):
        scale = sql_type.scale if sql_type.scale is not None else 4
        try:
            cleaned = _clean_numeric_str(value)
            return quantize_decimal(cleaned, scale)
        except (InvalidOperation, ValueError, TypeError):
            return None

    return str(value)


def _clean_numeric_str(value: object) -> object:
    if isinstance(value, str):
        cleaned = value
        cleaned = cleaned.replace("\u00a0", "").replace(" ", "")
        # Унифицируем десятичный разделитель
        cleaned = cleaned.replace(",", ".")
        return cleaned
    return value


def _find_failing_row(conn, table: Table, params: list[dict], start_index: int) -> str:
    """
    Пытаемся найти строку, на которой падает вставка, выполняя построчно в savepoint.
    Возвращаем текст с индексом и усечёнными данными.
    """
    for offset, row in enumerate(params):
        try:
            with conn.begin_nested():  # savepoint, чтобы не оставлять вставку
                conn.execute(table.insert(), [row])
        except Exception as exc:  # noqa: BLE001
            preview = str(row)
            if len(preview) > 500:
                preview = preview[:500] + "...(truncated)"
            return f"failing row index={start_index + offset}, data={preview}, error={exc}"
    return "failed row not isolated"
