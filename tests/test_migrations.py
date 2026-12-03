"""Alembic migration upgrade/downgrade tests on an isolated temporary database."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

EXPECTED_TABLES = {
    "alembic_version",
    "customers",
    "products",
    "quotations",
    "quotation_revisions",
    "quotation_items",
    "quotation_charges",
    "custom_pricing_details",
}


def test_alembic_upgrade_downgrade_upgrade(tmp_path: Path) -> None:
    """Verify Alembic migrations upgrade, downgrade, and re-upgrade cleanly."""
    test_db = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{test_db.as_posix()}"

    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    # 1. Upgrade to head
    command.upgrade(alembic_cfg, "head")
    engine = create_engine(db_url)
    try:
        tables_after_upgrade = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables_after_upgrade)
    finally:
        engine.dispose()

    # 2. Downgrade to base
    command.downgrade(alembic_cfg, "base")
    engine = create_engine(db_url)
    try:
        tables_after_downgrade = set(inspect(engine).get_table_names())
        assert tables_after_downgrade == {"alembic_version"}
    finally:
        engine.dispose()

    # 3. Re-upgrade to head
    command.upgrade(alembic_cfg, "head")
    engine = create_engine(db_url)
    try:
        tables_after_reupgrade = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables_after_reupgrade)
    finally:
        engine.dispose()
