import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'portal.db'}")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def create_database() -> None:
    import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "sqlite":
        additions = {
            "clusters": {
                "is_repeat": "BOOLEAN NOT NULL DEFAULT 0",
                "previous_cluster_id": "INTEGER NULL REFERENCES clusters(id)",
                "closed_at": "DATETIME NULL",
                "confirm_deadline": "DATETIME NULL",
                "escalated": "BOOLEAN NOT NULL DEFAULT 0",
                "escalation_reason": "VARCHAR(255) NULL",
                "severity": "VARCHAR(20) NULL",
                "severity_overridden": "BOOLEAN NOT NULL DEFAULT 0",
                "priority_reason": "TEXT NULL",
                "near_sensitive_location": "BOOLEAN NOT NULL DEFAULT 0",
                "nearby_feature": "VARCHAR(30) NULL",
                "deadline_at": "DATETIME NULL",
            },
            "reports": {
                "ai_suggested_category": "VARCHAR(100) NULL",
                "severity": "VARCHAR(20) NULL",
            },
        }
        with engine.begin() as connection:
            for table, table_additions in additions.items():
                columns = {
                    column["name"]
                    for column in inspect(engine).get_columns(table)
                }
                for name, definition in table_additions.items():
                    if name not in columns:
                        connection.execute(
                            text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
                        )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
