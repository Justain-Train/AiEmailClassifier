import os

import pytest

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://phish:phish@localhost:5432/phish_test"
)


@pytest.fixture(scope="session")
def database_url() -> str:
    return TEST_DATABASE_URL
