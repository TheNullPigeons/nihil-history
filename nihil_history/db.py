from __future__ import annotations

from contextlib import closing
from pathlib import Path
from importlib import resources
import sqlite3

from sqlalchemy import inspect
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from nihil_history.config import ensure_home, load_config, save_config


def get_engine():
    cfg = load_config()
    return create_engine(f"sqlite:///{cfg.db_path}", future=True)


_ready: set[Path] = set()


def _at_head(db_path: Path, migration_dir) -> bool:
    # Revision ids are the migration file stems, so the head is the highest one.
    head = max(p.name for p in migration_dir.joinpath("versions").iterdir() if p.name[0].isdigit()).removesuffix(".py")
    try:
        with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as conn:
            return conn.execute("SELECT version_num FROM alembic_version").fetchall() == [(head,)]
    except sqlite3.Error:
        return False


def init_db() -> None:
    cfg = load_config()
    if cfg.db_path in _ready:
        return
    migration_dir = resources.files("nihil_history").joinpath("alembic")
    if _at_head(cfg.db_path, migration_dir):
        _ready.add(cfg.db_path)
        return

    # Imported here: alembic costs ~100 ms and is only needed when the schema is behind.
    from alembic import command
    from alembic.config import Config

    def _run(db_path: Path) -> None:
        alembic_cfg = Config()
        alembic_cfg.set_main_option("script_location", str(migration_dir))
        alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
        engine = create_engine(f"sqlite:///{db_path}", future=True)
        db_inspector = inspect(engine)
        has_alembic = db_inspector.has_table("alembic_version")
        has_legacy_schema = db_inspector.has_table("engagements")
        if has_legacy_schema and not has_alembic:
            # Existing DB created before Alembic adoption: mark it migrated.
            command.stamp(alembic_cfg, "head")
            return
        try:
            command.upgrade(alembic_cfg, "head")
        except OperationalError as exc:
            message = str(exc).lower()
            if "already exists" in message:
                # Safety net for legacy DBs not stamped yet.
                command.stamp(alembic_cfg, "head")
                return
            raise

    try:
        _run(cfg.db_path)
        _ready.add(cfg.db_path)
    except OperationalError as exc:
        message = str(exc).lower()
        if "readonly" in message:
            # Move to writable fallback when historical path is not writable.
            new_db = ensure_home() / "history.db"
            cfg.db_path = new_db
            save_config(cfg)
            _run(new_db)
            _ready.add(new_db)
            return
        raise


def get_session() -> Session:
    engine = get_engine()
    factory = sessionmaker(bind=engine, future=True)
    return factory()
