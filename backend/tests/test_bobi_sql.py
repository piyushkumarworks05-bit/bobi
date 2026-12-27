from types import SimpleNamespace

import pytest

from bobi_sql import query
from analyst_engine.product.service import ApiFailure


def sample():
    return SimpleNamespace(columns=[{"id":"x", "name":'Order "ID"'}, {"id":"y", "name":"amount"}],
                           rows=[{"x":f"{n:04}", "y":str(n)} for n in range(501)])


def test_join():
    result = query(sample(), "SELECT count(*) FROM data JOIN lookup ON data.amount = lookup.amount", sample())
    assert result["rows"] == [["501"]]


def test_limits():
    result = query(sample(), "SELECT * FROM data")
    assert result["truncated"] and len(result["rows"]) == 500
    assert result["rows"][0] == ["0000", "0"]
    empty = query(sample(), 'SELECT "Order ""ID""" FROM data WHERE 0')
    assert empty == {"columns": ['Order "ID"'], "rows": [], "truncated": False}
    result = query(sample(), "SELECT MAX(CAST(amount AS INTEGER)) FROM data")
    assert result["rows"] == [["500"]]


@pytest.mark.parametrize("sql", [
    "SELECT * FROM sqlite_schema",
    "SELECT sqlite_version()",
    "WITH c AS (SELECT 1) DELETE FROM data",
    "SELECT * FROM data; SELECT 2",
    "SELECT * FROM pragma_database_list",
])
def test_denied(sql):
    with pytest.raises(ApiFailure):
        query(sample(), sql)
