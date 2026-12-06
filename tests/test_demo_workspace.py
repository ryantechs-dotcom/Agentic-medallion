"""Tests for the demo workspace and Bronze loading (no snapshot, network or model needed)."""

import duckdb
import pytest

from medrag.config import data_dir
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
    assert ws.schemas == ["mimic_demo_v1_0_core", "mimic_demo_v1_0_hosp", "mimic_demo_v1_0_icu"]


def test_load_files_quotes_reserved_names(tmp_path):
    ws_dir = workspace.create("reserved", root=tmp_path)
    ws = workspace.load_files(ws_dir, [("select.csv", PATIENTS)])
    assert _tables(ws) == ["bronze.select"]


def test_load_files_bad_file_leaves_no_partial_workspace(tmp_path):
    ws_dir = workspace.create("partial", root=tmp_path)
    with pytest.raises(ValueError, match="bad.csv"):
        workspace.load_files(ws_dir, [("good.csv", PATIENTS), ("bad.csv", b"")])
    assert not (ws_dir / workspace.BRONZE_FILE).exists()
