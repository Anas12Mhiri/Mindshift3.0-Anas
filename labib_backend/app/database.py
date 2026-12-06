from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass


def initialize(db_engine):
    with db_engine.begin() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        Base.metadata.create_all(bind=connection)
        if sqlite:
            columns = {column["name"] for column in inspect(connection).get_columns("routing_events")}
            migrations = {
                "baseline_energy_wh": "FLOAT",
                "baseline_water_ml": "FLOAT",
                "tier": "VARCHAR(20)",
                "engine": "VARCHAR(20) NOT NULL DEFAULT ''",
                "catalog_variant": "VARCHAR(160) NOT NULL DEFAULT ''",
                "escalated": "BOOLEAN NOT NULL DEFAULT 0",
                "baseline_carbon_g": "FLOAT NOT NULL DEFAULT 0",
            }
            for name, definition in migrations.items():
                if name not in columns:
                    connection.exec_driver_sql(f"ALTER TABLE routing_events ADD COLUMN {name} {definition}")
        events = Base.metadata.tables["routing_events"]
        connection.execute(events.update().where(events.c.prompt_preview != "").values(prompt_preview=""))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
