import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./healthcare.db")
engine_options = {"connect_args": {"check_same_thread": False}} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema(target_engine) -> None:
    Base.metadata.create_all(bind=target_engine)
    columns = {column["name"] for column in inspect(target_engine).get_columns("users")}
    profile_columns = {
        "first_name": "VARCHAR(80)",
        "last_name": "VARCHAR(80)",
        "phone_e164": "VARCHAR(32)",
    }
    with target_engine.begin() as connection:
        for name, sql_type in profile_columns.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE users ADD COLUMN {name} {sql_type}"))
        connection.execute(
            text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_phone_e164 ON users (phone_e164)")
        )
        connection.execute(text("DROP TABLE IF EXISTS otp_send_attempts"))
        connection.execute(text("DROP TABLE IF EXISTS otp_challenges"))
