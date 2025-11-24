from pathlib import Path

from sqlalchemy import text

from .factory import get_engine
from .loader_components import (
    DataService,
    LoadContext,
    LoadResult,
    LogService,
    Modes,
    SchemaService,
    Statuses,
    read_excel_file,
    safe_md5,
    utils,
)


def load_excel_to_table(file_path: str, db_name: str, table_name: str) -> dict:
    """
    Загружает XLSX-файл в таблицу MS SQL Server по алгоритму из ТЗ.
    Возвращает JSON-совместимый dict (см. README).
    """
    engine = get_engine(db_name)
    file_path_obj = Path(file_path)
    ctx = LoadContext(
        file_path=file_path_obj,
        db_name=db_name,
        table_name=table_name,
        engine=engine,
        file_hash=safe_md5(file_path_obj),
        file_name=file_path_obj.name,
    )

    log_service = LogService()
    schema_service = SchemaService(engine.dialect)
    data_service = DataService(engine)
    warnings: list[str] = []

    log_id = None
    mode = None
    old_table_name = None
    row_count = 0
    inserted_rows = 0
    stage_table_name = None

    try:
        # Шаг 1: подготовка и проверка дублей
        with engine.begin() as conn:
            log_service.ensure(conn)
            duplicate = log_service.find_duplicate(conn, ctx.file_hash, ctx.db_name, ctx.table_name)
            if duplicate:
                log_id = log_service.insert_start(conn, ctx)
                message = (
                    f"File already processed (log_id={duplicate.id}, "
                    f"db={duplicate.db_name}, table={duplicate.table_name})"
                )
                log_service.update(
                    conn,
                    log_id,
                    {
                        "status": Statuses.FAILED,
                        "finished_at": utils.utc_now(),
                        "error_message": message,
                        "mode": None,
                        "row_count": 0,
                        "inserted_rows": 0,
                        "old_table_name": None,
                    },
                )
                return LoadResult(
                    status=Statuses.FAILED,
                    mode=None,
                    db_name=ctx.db_name,
                    table_name=ctx.table_name,
                    old_table_name=None,
                    file_path=str(ctx.file_path),
                    row_count=0,
                    inserted_rows=0,
                    log_id=log_id,
                    error_message=message,
                ).to_dict()
            log_id = log_service.insert_start(conn, ctx)

        # Шаг 2: читаем Excel и определяем схему
        df = read_excel_file(ctx.file_path)
        excel_schema, schema_warnings = schema_service.infer_schema(df)
        warnings.extend(schema_warnings)
        row_count = len(df)

        with engine.begin() as conn:
            log_service.update(conn, log_id, {"row_count": row_count})

        # Шаг 3: сравниваем/создаём схему
        with engine.begin() as conn:
            schema_exists = schema_service.table_exists(conn, ctx.table_name)
            db_schema = schema_service.get_db_schema(conn, ctx.table_name) if schema_exists else {}
        mode = schema_service.decide_mode(excel_schema, db_schema)

        if mode == Modes.RECREATE:
            old_table_name = schema_service.build_old_table_name(ctx.table_name)
            stage_table_name = f"{ctx.table_name}_stage_{utils.utc_now().strftime('%Y%m%d_%H%M%S')}"
            with engine.begin() as conn:
                log_service.update(conn, log_id, {"mode": mode, "old_table_name": old_table_name})
            with engine.begin() as conn:
                conn.execute(text("SET XACT_ABORT ON"))
                stage_table = schema_service.create_table(conn, stage_table_name, excel_schema)
                inserted_rows = data_service.insert_dataframe(stage_table_name, df, conn=conn, table=stage_table)
                schema_service.rename_table(conn, ctx.table_name, old_table_name)
                schema_service.rename_table(conn, stage_table_name, ctx.table_name)

        elif mode == Modes.CREATE:
            with engine.begin() as conn:
                log_service.update(conn, log_id, {"mode": mode, "old_table_name": None})
            with engine.begin() as conn:
                conn.execute(text("SET XACT_ABORT ON"))
                new_table = schema_service.create_table(conn, ctx.table_name, excel_schema)
                inserted_rows = data_service.insert_dataframe(ctx.table_name, df, conn=conn, table=new_table)

        else:  # APPEND
            with engine.begin() as conn:
                log_service.update(conn, log_id, {"mode": mode, "old_table_name": None})
            with engine.begin() as conn:
                conn.execute(text("SET XACT_ABORT ON"))
                inserted_rows = data_service.insert_dataframe(ctx.table_name, df, conn=conn)

        with engine.begin() as conn:
            log_service.update(
                conn,
                log_id,
                {
                    "inserted_rows": inserted_rows,
                    "status": Statuses.SUCCESS,
                    "finished_at": utils.utc_now(),
                    "error_message": None,
                },
            )

        return LoadResult(
            status=Statuses.SUCCESS,
            mode=mode,
            db_name=ctx.db_name,
            table_name=ctx.table_name,
            old_table_name=old_table_name,
            file_path=str(ctx.file_path),
            row_count=row_count,
            inserted_rows=inserted_rows,
            log_id=log_id,
            error_message="",
            warnings=warnings,
        ).to_dict()
    except Exception as exc:  # noqa: BLE001
        error_text = str(exc)
        if log_id is not None:
            with engine.begin() as conn:
                log_service.update(
                    conn,
                    log_id,
                    {
                        "status": Statuses.FAILED,
                        "finished_at": utils.utc_now(),
                        "error_message": error_text,
                    },
                )

        return LoadResult(
            status=Statuses.FAILED,
            mode=mode,
            db_name=ctx.db_name,
            table_name=ctx.table_name,
            old_table_name=old_table_name,
            file_path=str(ctx.file_path),
            row_count=row_count,
            inserted_rows=inserted_rows,
            log_id=log_id,
            error_message=error_text,
            warnings=warnings,
        ).to_dict()
