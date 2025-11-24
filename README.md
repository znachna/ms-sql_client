# mssql-client

Мини-библиотека, помогающая собирать URL и создавать SQLAlchemy `Engine` для подключения к Microsoft SQL Server через `pyodbc`. Хранит настройки в `.env` и поддерживает доверенное подключение Windows и SQL-аутентификацию.

## Требования
- Python 3.10+
- Установленный ODBC-драйвер для SQL Server (например, `ODBC Driver 18 for SQL Server`)
- Excel-файлы читаются через `pandas` + `openpyxl`
- Доступ к нужному серверу/экземпляру SQL Server

## Установка
```bash
python -m venv .venv
.venv\\Scripts\\activate  # Windows PowerShell
pip install -e .
```

## Настройка окружения
Создайте файл `.env` в корне проекта со значениями подключения:
```ini
DB_DRIVER=ODBC Driver 18 for SQL Server
DB_SERVER=SERVER\\INSTANCE
DB_USER=sa            # необязательно; если не задан, используется доверенное подключение Windows
DB_PASSWORD=yourPass  # обязательно, если указан DB_USER
DB_TRUST_SERVER_CERT=yes  # чтобы подавить ошибку про недоверенный сертификат в dev
# DB_ENCRYPT=yes             # опционально: явно управлять Encrypt=yes|no
```

### Windows-авторизация (без логина/пароля)
Если доступ настроен через доменную учётку и логин/пароль не используются:
- Оставьте `DB_USER` и `DB_PASSWORD` пустыми в `.env` (или удалите строки).
- Убедитесь, что доменная учётка имеет права на нужную базу.
- При необходимости задайте `DB_TRUST_SERVER_CERT=yes` (по умолчанию уже yes).

> Примечание: пакет сам ищет `.env` рядом с каталогом `mssql_client`, даже если вызывается из другого рабочего каталога. При запуске из внешней программы убедитесь, что этот `.env` доступен либо передайте переменные окружения явно.

## Быстрое подключение
```python
from sqlalchemy import text
from mssql_client import get_engine, make_connection_url

engine = get_engine("MyDatabase")

with engine.connect() as conn:
    conn.execute(text("SELECT 1"))

# либо получить URL отдельно
url = make_connection_url("MyDatabase")
print(url)
```

## Загрузка Excel в таблицу
API соответствует ТЗ:
```python
from mssql_client import load_excel_to_table

result = load_excel_to_table(
    file_path="data.xlsx",
    db_name="MyDatabase",
    table_name="target_table",  # можно указать с схемой: dbo.target_table
)
print(result)
```

Возвращаемый словарь:
```json
{
  "status": "success" | "failed",
  "mode": "create" | "append" | "recreate",
  "db_name": "string",
  "table_name": "string",
  "old_table_name": "string or null",
  "file_path": "string",
  "row_count": "integer",
  "inserted_rows": "integer",
  "log_id": "integer",
  "error_message": "string"
}
```

Краткий алгоритм:
- Читает Excel, определяет типы столбцов по всем строкам (INT / DECIMAL(38,4) / DECIMAL(38,0) / DATETIME2 / NVARCHAR(255) / NVARCHAR(MAX)).
- Проверяет существующую таблицу (игнорируя столбец `id`) и выбирает режим: create / append / recreate.
- Ведёт лог в таблице `_mssql_client_log` (создаётся при необходимости), пишет MD5 файла, статус, количества строк и ошибок.
- Загружает данные батчами по 500 строк.
- Если в логе уже есть успешная загрузка того же файла (по MD5) в ту же базу и таблицу — новая загрузка не выполняется, возвращается `status="failed"` с пояснением и ссылкой на прежний `log_id`.
- DDL/DML выполняется через SQLAlchemy Core; сырой SQL остался только для `sp_rename` при режиме `recreate`.

## Принципы разработки
- Код должен оставаться модульным и расширяемым: отдельные сервисы для логирования, работы со схемой и вставки данных. При доработках придерживайтесь этой структуры.
- Для сторонних разработчиков:
  - Основная точка входа: `mssql_client.load_excel_to_table(file_path, db_name, table_name)`.
  - Архитектура: `LogService` (создание/обновление логов), `SchemaService` (проверка/создание/переименование таблиц, сравнение схем), `DataService` (вставка батчами). Расширения (например, новые режимы загрузки или проверка дублей) добавляйте через эти сервисы.
  - Структура кода: вспомогательные модули лежат в `mssql_client/loader_components/` (logging.py, schema.py, data.py, excel.py, utils.py, models.py); orchestrator — `mssql_client/loader.py`.
  - Константы режимов/статусов вынесены в `loader_components/constants.py` (`Modes`, `Statuses`) — не хардкодьте строки.
  - Детектор типов: анализирует все строки столбца. INT используется только если значения не превышают int32; иначе берётся DECIMAL(38,0). Для дробных чисел — DECIMAL(38,4), текст >=255 — NVARCHAR(MAX).
  - Если нужен иной детектор типов — замените `_infer_column_type` или подмешайте свои правила.
  - Повторная загрузка того же файла (по MD5) в ту же базу/таблицу возвращает `failed` с ссылкой на прежний `log_id`.
  - Диагностика вставки: при падении батча показывается индекс проблемной строки и её содержимое (усечённое).
  - Транзакционный recreate: данные грузятся во временную staging-таблицу, затем в одной транзакции старая таблица переименовывается в `<name>_old_*`, staging — в боевую. При ошибке транзакция откатывается, исходная таблица остаётся на месте.

## Типичная ошибка подключения (SSL)
Сообщение вида:
```
[Microsoft][ODBC Driver 18 for SQL Server]SSL Provider: The certificate chain was issued by an authority that is not trusted.
```
Решение для dev/стендов без доверенных сертификатов:
- В `.env` установите `DB_TRUST_SERVER_CERT=yes` (значение по умолчанию уже yes).
- При необходимости явно задайте `DB_ENCRYPT=yes` или `DB_ENCRYPT=no`.
В продуктиве предпочтительнее установить доверенный сертификат вместо отключения проверки.

## Ошибки доступа к базе (18456/4060)
Если видите комбинацию:
```
Login failed for user 'DOMAIN\\user' (18456)
Cannot open database "<db_name>" requested by the login. The login failed. (4060)
```
Чаще всего:
- указано неверное имя базы (`db_name`/Initial Catalog);
- у текущей учётки нет прав на эту базу.
Проверьте правильность `db_name` и убедитесь, что доменная учётка (или логин из `.env`) имеет права на базу.

## Документация и ошибки
- Актуальные замечания и зафиксированные ошибки: см. `ERRORS.md`.
- Докстринги в коде содержат краткие подсказки по использованию.

## Полезные заметки
- Если `DB_USER` пустой, соединение пытается использовать доверенную аутентификацию Windows (`trusted_connection=yes`).
- Убедитесь, что значение `DB_DRIVER` совпадает с названием установленного ODBC-драйвера в системе.
