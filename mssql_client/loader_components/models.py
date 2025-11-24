from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from sqlalchemy.engine import Engine
from sqlalchemy.sql.sqltypes import TypeEngine

Schema = Dict[str, TypeEngine]
Batch = List[dict]


@dataclass
class LoadResult:
    """Структура ответа API, удобная для сериализации в dict."""

    status: str
    mode: str | None
    db_name: str
    table_name: str
    old_table_name: str | None
    file_path: str
    row_count: int
    inserted_rows: int
    log_id: int | None
    error_message: str
    warnings: list[str] | None = None

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "mode": self.mode,
            "db_name": self.db_name,
            "table_name": self.table_name,
            "old_table_name": self.old_table_name,
            "file_path": self.file_path,
            "row_count": self.row_count,
            "inserted_rows": self.inserted_rows,
            "log_id": self.log_id,
            "error_message": self.error_message,
            "warnings": self.warnings or [],
        }


@dataclass
class LoadContext:
    """Контекст текущей загрузки (параметры и вычисленные артефакты)."""

    file_path: Path
    db_name: str
    table_name: str
    engine: Engine
    file_hash: str | None
    file_name: str
