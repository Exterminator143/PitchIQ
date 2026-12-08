import duckdb
import pytest

from app.database.connection import dataset_path, open_readonly
from app.database.queries import execute_readonly_query
from app.database.validator import UnsafeSQL, UnknownColumn, validate_sql

SCHEMA = {"records": {"product": "VARCHAR", "sales": "BIGINT"}}

@pytest.mark.parametrize("sql", [
    "DELETE FROM records", "DROP TABLE records", "UPDATE records SET sales = 1",
    "INSERT INTO records VALUES ('a', 1)", "CREATE TABLE other (a INT)",
    "TRUNCATE records", "ALTER TABLE records ADD test INT",
    "SELECT * FROM records; SELECT 2", "COPY records TO 'out.csv'",
    "ATTACH 'other.db' AS other", "DETACH other", "INSTALL httpfs", "LOAD httpfs",
    "PRAGMA version", "CALL checkpoint()", "SET threads = 4",
    "SELECT * FROM other_dataset", "SELECT * FROM information_schema.tables",
    "SELECT * FROM dataset_metadata",
    "WITH permitted AS (SELECT * FROM dataset_metadata) SELECT * FROM permitted",
    "SELECT * FROM main.records", "SELECT * FROM read_csv_auto('sample.csv')",
    "SELECT * FROM 'sample.csv'", "SELECT * FROM 'https://example.com/sample.csv'",
    "SELECT COALESCE((SELECT product FROM read_csv('sample.csv') LIMIT 1), 'missing') FROM records",
    "WITH x AS (SELECT * FROM duckdb_tables()) SELECT * FROM x",
    "SELECT a.product FROM records a JOIN duckdb_tables() b ON TRUE",
    "WITH RECURSIVE n AS (SELECT 1) SELECT * FROM n",
    "SELECT * FROM records WHERE EXISTS (SELECT 1 FROM other_dataset)",
    "SELECT getenv('GEMINI_API_KEY')",
])
def test_reject_unsafe_sql(sql):
    with pytest.raises(UnsafeSQL):
        validate_sql(sql, SCHEMA)

def test_aliases_and_ctes(generic):
    sql = validate_sql("""WITH totals AS (
        SELECT r.product, SUM(r.sales) AS total FROM records r GROUP BY r.product
    ) SELECT a.product, a.total, RANK() OVER (ORDER BY a.total DESC) AS ranking
    FROM totals a JOIN records b ON a.product = b.product
    WHERE b.sales BETWEEN 1 AND 100 ORDER BY a.total DESC""", SCHEMA)
    assert execute_readonly_query(generic, sql)["rows"] == [
        {"product": "Oranges", "total": 8, "ranking": 1},
        {"product": "Apples", "total": 5, "ranking": 2},
    ]

def test_approved_columns_only():
    with pytest.raises(UnknownColumn):
        validate_sql("SELECT r.unknown FROM records AS r", SCHEMA)

def test_empty_results(generic):
    sql = validate_sql("SELECT product FROM records WHERE sales > 20", SCHEMA)
    output = execute_readonly_query(generic, sql)
    assert output["rows"] == []
    assert output["columns"] == ["product"]

def test_simultaneous_readonly_connections(generic):
    path = dataset_path(generic)
    with open_readonly(path) as first, open_readonly(path) as second:
        assert first.execute("SELECT COUNT(*) FROM records").fetchone() == (2,)
        assert second.execute("SELECT COUNT(*) FROM records").fetchone() == (2,)

def test_result_row_bound(directory):
    from app.database.ingestion import ingest
    dataset = ingest(("sales\n" + "\n".join(str(n) for n in range(510))).encode(), "large.csv")
    sql = validate_sql("SELECT sales FROM records ORDER BY sales DESC", {"records": {"sales": "BIGINT"}})
    output = execute_readonly_query(dataset["id"], sql)
    assert len(output["rows"]) == 500
    assert output["rows"][0] == {"sales": 509}
    assert output["truncated"] is True

def test_readonly_engine_and_configuration(generic):
    with open_readonly(dataset_path(generic)) as con:
        mode, *settings = con.execute("""SELECT current_setting('access_mode'), current_setting('enable_external_access'),
                        current_setting('autoinstall_known_extensions'), current_setting('autoload_known_extensions'),
                        current_setting('allow_unsigned_extensions'), current_setting('threads'),
                        current_setting('lock_configuration')""").fetchone()
        assert mode.lower() == "read_only"
        assert settings == [False, False, False, False, 2, True]
        for sql in ["CREATE TABLE forbidden (v INT)", "SET enable_external_access=true", "SELECT * FROM read_csv('test.csv')"]:
            with pytest.raises(duckdb.Error):
                con.execute(sql)

