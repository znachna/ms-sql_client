from sqlalchemy.engine import URL
from sqlalchemy import create_engine

from . import config


def make_connection_url(db_name: str) -> URL:
    """
    Формирует URL подключения к базе данных Microsoft SQL Server.
    Поддерживает доверенное подключение Windows (когда DB_USER не задан)
    и SQL-аутентификацию с логином и паролем.
    """
    drivername = "mssql+pyodbc"
    query = {"driver": config.DB_DRIVER}
    if config.DB_TRUST_SERVER_CERT:
        query["TrustServerCertificate"] = config.DB_TRUST_SERVER_CERT
    if config.DB_ENCRYPT:
        query["Encrypt"] = config.DB_ENCRYPT

    if config.DB_USER is None:
        query["trusted_connection"] = "yes"
        return URL.create(
            drivername=drivername,
            host=config.DB_SERVER,
            database=db_name,
            query=query,
        )

    return URL.create(
        drivername=drivername,
        username=config.DB_USER,
        password=config.DB_PASSWORD,
        host=config.DB_SERVER,
        database=db_name,
        query=query,
    )


def get_engine(db_name: str):
    """Возвращает SQLAlchemy Engine для указанной базы данных."""
    url = make_connection_url(db_name)
    return create_engine(url, pool_pre_ping=True)
