import os

import pytest

from app import db

# Tests wipe the tables, so they use their own variable and never DATABASE_URL.
TEST_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def conn():
    if not TEST_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    with db.connect(TEST_URL) as c:
        db.init_schema(c)
        c.execute("TRUNCATE checks, incidents")
        yield c
