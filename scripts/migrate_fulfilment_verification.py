"""Upgrade only the isolated verification database to the current schema."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
from api.v1.utils.config import settings
from alembic.config import Config
from alembic import command

assert settings.DB_NAME == "backend_verify"
command.upgrade(Config("alembic.ini"), "head")
