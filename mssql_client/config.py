import os
from pathlib import Path

from dotenv import load_dotenv

# Загружаем .env: сначала из корня проекта (рядом с пакетом), затем из cwd.
_DOTENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_DOTENV_PATH)
load_dotenv()

DB_DRIVER = os.getenv("DB_DRIVER")
DB_SERVER = os.getenv("DB_SERVER")
DB_USER = os.getenv("DB_USER") or None
DB_PASSWORD = os.getenv("DB_PASSWORD") or None
# Управление TLS при подключении: по умолчанию доверяем сертификату сервера,
# чтобы избежать ошибок вида "certificate chain was issued by an authority that is not trusted".
DB_TRUST_SERVER_CERT = os.getenv("DB_TRUST_SERVER_CERT") or "yes"
# Можно явно указать Encrypt=yes|no (по умолчанию используется драйвером)
DB_ENCRYPT = os.getenv("DB_ENCRYPT") or None
