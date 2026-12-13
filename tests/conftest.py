import pytest

from examples.make_shop_db import build


@pytest.fixture(scope="session")
def shop_db(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("db") / "shop.duckdb")
    build(path)
    return path
