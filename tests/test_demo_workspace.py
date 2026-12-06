"""Tests for the demo workspace and Bronze loading (no snapshot, network or model needed)."""

import duckdb
import pytest

from medrag.config import data_dir, load_config
from medrag_demo import workspace

PATIENTS = b"patient_id,Admit Date\n1,2024-01-01\n2,2024-02-03\n"
VISITS = b"visit_id,patient_id\n10,1\n11,2\n12,2\n"


def _tables(ws):
    con = workspace.connect(ws)
    try:
        return sorted(row[0] + "." + row[1] for row in con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_schema = 'bronze'").fetchall())
    finally:
        con.close()


def test_load_files_creates_bronze_tables(tmp_path):
    ws_dir = workspace.create("Demo One", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("patients.csv", PATIENTS), ("visits.csv", VISITS)])
    assert _tables(ws) == ["bronze.patients", "bronze.visits"]
    assert ws.schemas == ["bronze"]
    assert not ws.is_sample


def test_load_files_sanitizes_names(tmp_path):
    ws_dir = workspace.create("names", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("My Visits (2024).csv", PATIENTS),
                                       ("my-visits-2024.csv", PATIENTS)])
    assert _tables(ws) == ["bronze.my_visits_2024", "bronze.my_visits_2024_2"]
    con = workspace.connect(ws)
    columns = [row[0] for row in con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'my_visits_2024' ORDER BY ordinal_position").fetchall()]
    con.close()
    assert "admit_date" in columns


def test_load_files_parquet(tmp_path):
    source = tmp_path / "src.parquet"
    con = duckdb.connect()
    con.execute(f"COPY (SELECT 1 AS a, 'x' AS b) TO '{source.as_posix()}' (FORMAT parquet)")
    con.close()
    ws_dir = workspace.create("pq", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("2024 Labs.parquet", source.read_bytes())])
    assert _tables(ws) == ["bronze.t_2024_labs"]


def test_load_files_rejects_other_extension(tmp_path):
    ws_dir = workspace.create("bad", root=tmp_path)
    with pytest.raises(ValueError):
        workspace.load_files(ws_dir, [("notes.txt", b"hello")])


def test_load_files_refuses_data_dir():
    ws_dir = data_dir() / "x"
    with pytest.raises(ValueError):
        workspace.load_files(ws_dir, [("patients.csv", PATIENTS)])
    assert not ws_dir.exists()


def test_connect_is_read_only(tmp_path):
    ws_dir = workspace.create("ro", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("patients.csv", PATIENTS)])
    con = workspace.connect(ws)
    try:
        with pytest.raises(duckdb.Error):
            con.execute("CREATE TABLE bronze.z (a INT)")
    finally:
        con.close()


def test_open_existing_never_writes(tmp_path):
    ws_dir = workspace.create("again", root=tmp_path)
    first = workspace.load_files(ws_dir, [("patients.csv", PATIENTS)])
    before = first.db_path.stat().st_mtime_ns
    ws = workspace.open_existing(first.db_path)
    assert ws.schemas == ["bronze"]
    assert first.db_path.stat().st_mtime_ns == before


def test_bronze_profile_rows(tmp_path):
    ws_dir = workspace.create("prof", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("patients.csv", PATIENTS)])
    rows = workspace.bronze_profile(ws, top_k=3)
    assert sorted(row["column"] for row in rows) == ["admit_date", "patient_id"]
    assert {row["schema"] for row in rows} == {"bronze"}


def test_safe_name():
    assert workspace.safe_name("My Visits (2024)") == "my_visits_2024"
    assert workspace.safe_name("2024") == "t_2024"
    assert workspace.safe_name("!!!") == "t"


def test_sample_points_at_snapshot():
    ws = workspace.sample()
    assert ws.is_sample
    assert ws.root == workspace.default_root() / "sample"
    assert ws.schemas == list(load_config("p2")["p2"]["source_schemas"])


def test_load_files_quotes_reserved_names(tmp_path):
    ws_dir = workspace.create("reserved", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("select.csv", PATIENTS)])
    assert _tables(ws) == ["bronze.select"]


def test_load_files_bad_file_leaves_no_partial_workspace(tmp_path):
    ws_dir = workspace.create("partial", root=tmp_path)
    with pytest.raises(ValueError, match="bad.csv"):
        workspace.load_files(ws_dir, [("good.csv", PATIENTS), ("bad.csv", b"")])
    assert not (ws_dir / workspace.BRONZE_FILE).exists()


def _duckdb_file(path, sql):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    try:
        con.execute(sql)
    finally:
        con.close()
    return path


def test_open_existing_root_is_never_beside_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "default_root", lambda: tmp_path / "roots")
    path = _duckdb_file(tmp_path / "elsewhere" / "My Store.duckdb",
                        "CREATE SCHEMA s; CREATE TABLE s.t (a INT)")
    ws = workspace.open_existing(path)
    assert ws.root.parent == tmp_path / "roots"
    assert ws.root.name.startswith("my_store_")
    assert ws.root.parent != path.parent and not ws.is_sample
    assert ws.db_path == path


def test_open_existing_project_db_is_the_sample(tmp_path, monkeypatch):
    path = _duckdb_file(tmp_path / "project.duckdb", "CREATE TABLE t (a INT)")
    monkeypatch.setattr(workspace, "db_path", lambda: path)
    monkeypatch.setattr(workspace, "default_root", lambda: tmp_path / "roots")
    ws = workspace.open_existing(path)
    assert ws.is_sample and ws.root == tmp_path / "roots" / "sample"


def test_open_existing_refuses_root_in_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(workspace, "default_root", lambda: tmp_path / "data" / "ws")
    path = _duckdb_file(tmp_path / "x.duckdb", "CREATE TABLE t (a INT)")
    with pytest.raises(ValueError, match="data snapshot"):
        workspace.open_existing(path)


def test_open_existing_lists_main_schema(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "default_root", lambda: tmp_path / "roots")
    path = _duckdb_file(tmp_path / "plain.duckdb",
                        "CREATE TABLE patients (id INT); INSERT INTO patients VALUES (1)")
    ws = workspace.open_existing(path)
    assert ws.schemas == ["main"]
    rows = workspace.bronze_profile(ws, top_k=3)
    assert [(r["schema"], r["table"], r["column"]) for r in rows] == [("main", "patients", "id")]


def test_load_files_parquet_normalizes_columns(tmp_path):
    source = tmp_path / "cols.parquet"
    con = duckdb.connect()
    con.execute("COPY (SELECT 1 AS \"Admit Date\", 2 AS \"a b\", 3 AS \"a/b\") "
                f"TO '{source.as_posix()}' (FORMAT parquet)")
    con.close()
    ws = workspace.load_files(tmp_path / "pq", [("cols.parquet", source.read_bytes())])
    con = workspace.connect(ws)
    try:
        columns = [row[0] for row in con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'cols' ORDER BY ordinal_position").fetchall()]
        assert con.execute("SELECT admit_date, a_b, a_b_2 FROM bronze.cols").fetchall() == [
            (1, 2, 3)]
    finally:
        con.close()
    assert columns == ["admit_date", "a_b", "a_b_2"]


def test_failed_load_keeps_existing_workspace(tmp_path):
    ws_dir = workspace.create("keep", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("a.csv", PATIENTS)])
    with pytest.raises(ValueError, match="bad.csv"):
        workspace.load_files(ws_dir, [("b.csv", VISITS), ("bad.csv", b"")])
    assert _tables(ws) == ["bronze.a"]


def test_load_os_error_leaves_no_workspace_file(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(workspace.tempfile, "TemporaryDirectory", broken)
    ws_dir = workspace.create("oserr", root=tmp_path)
    with pytest.raises(ValueError, match="could not load patients.csv: disk full"):
        workspace.load_files(ws_dir, [("patients.csv", PATIENTS)])
    assert not (ws_dir / workspace.BRONZE_FILE).exists()


def test_open_existing_same_stem_gets_separate_roots(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "default_root", lambda: tmp_path / "roots")
    first = _duckdb_file(tmp_path / "a" / "store.duckdb", "CREATE TABLE t (a INT)")
    second = _duckdb_file(tmp_path / "b" / "store.duckdb", "CREATE TABLE t (a INT)")
    assert workspace.open_existing(first).root != workspace.open_existing(second).root
    assert workspace.open_existing(first).root == workspace.open_existing(first).root
