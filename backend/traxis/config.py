import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, make_url, text


load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class ConfigError(Exception):
    pass


def setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or "[YOUR-" in value or value.startswith("YOUR_"):
        raise ConfigError(name)
    return value


def database_url():
    try:
        url = make_url(setting("DATABASE_URL"))
    except Exception:
        raise ConfigError("DATABASE_URL") from None
    if not url.drivername.startswith(("postgresql", "postgres")):
        raise ConfigError("DATABASE_URL")
    sslmode = url.query.get("sslmode", "require")
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise ConfigError("DATABASE_URL")
    return url.set(drivername="postgresql+psycopg").update_query_dict({"sslmode": sslmode})


def db_engine():
    return create_engine(
        database_url(), pool_pre_ping=True, pool_size=3, max_overflow=2,
        hide_parameters=True, connect_args={"connect_timeout": 8},
    )


def check_connection(engine):
    with engine.connect() as connection:
        connection.execute(text("select 1"))


if __name__ == "__main__":
    try:
        check_connection(db_engine())
    except ConfigError as error:
        raise SystemExit(str(error)) from None
    except Exception:
        raise SystemExit("PostgreSQL connection failed. Check DATABASE_URL and network access.") from None
    print("PostgreSQL connection verified over TLS.")

def review_minutes():
    value = os.getenv("TRAXIS_REVIEW_SLA_MINUTES", "30")
    return int(value) if value.isdecimal() and 1 <= len(value) <= 4 and 1 <= int(value) <= 1440 else 30
