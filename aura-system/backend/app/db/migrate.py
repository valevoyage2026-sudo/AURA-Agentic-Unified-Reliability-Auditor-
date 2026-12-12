"""Runs Alembic migrations from application code."""

from pathlib import Path

from alembic import command
from alembic.config import Config

_BACKEND = Path(__file__).resolve().parents[2]


def upgrade_to_head(connection=None) -> None:
    cfg = Config(str(_BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND / "migrations"))
    if connection is not None:
        cfg.attributes["connection"] = connection
    command.upgrade(cfg, "head")
