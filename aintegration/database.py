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
        columns = {
            column["name"]
            for column in inspect(engine).get_columns("clusters")
        }
        additions = {
            "is_repeat": "BOOLEAN NOT NULL DEFAULT 0",
            "previous_cluster_id": "INTEGER NULL REFERENCES clusters(id)",
            "closed_at": "DATETIME NULL",
            "confirm_deadline": "DATETIME NULL",
            "escalated": "BOOLEAN NOT NULL DEFAULT 0",
            "escalation_reason": "VARCHAR(255) NULL",
        }
        with engine.begin() as connection:
            for name, definition in additions.items():
                if name not in columns:
                    connection.execute(
                        text(f"ALTER TABLE clusters ADD COLUMN {name} {definition}")
                    )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
