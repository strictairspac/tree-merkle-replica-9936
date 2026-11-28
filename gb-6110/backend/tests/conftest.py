import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_DB_DIR = tempfile.mkdtemp(prefix="gb6110-quota-test-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_DB_DIR}/workbench.db")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6390/0")
os.environ.setdefault("JWT_SECRET", "quota-test-secret")
os.environ.setdefault("DEMO_PASSWORD", "quota-test-password")
os.environ.setdefault("SEED_DEMO", "false")

import pytest  # noqa: E402

from scripts.seed_demo import setup_schema  # noqa: E402
from src.config.resources import engine  # noqa: E402
from src.models.base import metadata  # noqa: E402

setup_schema()


@pytest.fixture(autouse=True)
def clean_tables():
    with engine.begin() as db:
        for table in reversed(metadata.sorted_tables):
            db.execute(table.delete())
    yield
