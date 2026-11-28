from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BACKEND


class Base(DeclarativeBase):
    pass


class Database:
    def __init__(self, path):
        self.path = path
        self.engine = create_engine(URL.create("sqlite", database=str(path)), connect_args={"timeout": 10})
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")

    def migrate(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        config = Config()
        config.set_main_option("script_location", str(BACKEND / "alembic").replace("%", "%%"))
        with self.engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    @contextmanager
    def write(self):
        with self.sessions.begin() as session:
            # Acquire the SQLite write lock before reading rows involved in updates.
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session

    def read(self) -> Session:
        return self.sessions()
