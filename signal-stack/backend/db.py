from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.config import settings


engine = create_engine(
    settings.sqlalchemy_database_url,
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def create_tables() -> None:
    import backend.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE interview_qa "
                    "ADD COLUMN IF NOT EXISTS why_asking TEXT"
                )
            )
            connection.execute(
                text(
                    "ALTER TABLE documents "
                    "ADD COLUMN IF NOT EXISTS classification_tags JSON"
                )
            )
            connection.execute(
                text(
                    "ALTER TABLE documents "
                    "ADD COLUMN IF NOT EXISTS triage_status "
                    "VARCHAR(32) NOT NULL DEFAULT 'pending'"
                )
            )
            connection.execute(
                text(
                    "ALTER TABLE documents "
                    "ADD COLUMN IF NOT EXISTS triage_score FLOAT"
                )
            )
            connection.execute(
                text(
                    "ALTER TABLE documents "
                    "ADD COLUMN IF NOT EXISTS triage_reason TEXT"
                )
            )
            connection.execute(
                text(
                    "ALTER TABLE internal_findings "
                    "ADD COLUMN IF NOT EXISTS quotes JSON"
                )
            )
    elif "why_asking" not in {
        column["name"] for column in inspect(engine).get_columns("interview_qa")
    }:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE interview_qa ADD COLUMN why_asking TEXT")
            )
    if engine.dialect.name != "postgresql" and "classification_tags" not in {
        column["name"] for column in inspect(engine).get_columns("documents")
    }:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE documents ADD COLUMN classification_tags JSON")
            )
    if engine.dialect.name != "postgresql":
        document_columns = {
            column["name"] for column in inspect(engine).get_columns("documents")
        }
        with engine.begin() as connection:
            if "triage_status" not in document_columns:
                connection.execute(
                    text(
                        "ALTER TABLE documents ADD COLUMN triage_status "
                        "VARCHAR(32) NOT NULL DEFAULT 'pending'"
                    )
                )
            if "triage_score" not in document_columns:
                connection.execute(
                    text("ALTER TABLE documents ADD COLUMN triage_score FLOAT")
                )
            if "triage_reason" not in document_columns:
                connection.execute(
                    text("ALTER TABLE documents ADD COLUMN triage_reason TEXT")
                )
    if engine.dialect.name != "postgresql" and "quotes" not in {
        column["name"] for column in inspect(engine).get_columns("internal_findings")
    }:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE internal_findings ADD COLUMN quotes JSON")
            )
