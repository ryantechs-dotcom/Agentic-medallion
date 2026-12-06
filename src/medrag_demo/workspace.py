"""Demo workspaces: user files loaded as a Bronze schema, or the project snapshot.

The only writable DuckDB connection in the demo is in `load_files`, which writes a new
`workspace.duckdb` inside a workspace folder. It refuses any folder under the frozen data snapshot
(`medrag.config.data_dir()`). Every other access goes through `medrag.db.connect` (read-only).
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import duckdb

from medrag import db
from medrag.config import data_dir, db_path, load_config
from medrag.verify.profile import profile_column
from medrag_p3.bronze_profile import flatten, list_columns, validate_profile

BRONZE_SCHEMA = "bronze"
# Not "bronze.duckdb": a catalog named like the schema makes `bronze.<table>` ambiguous.
BRONZE_FILE = "workspace.duckdb"


@dataclass
class Workspace:
    """A DuckDB file plus the schemas the demo treats as Bronze."""

    root: Path
    db_path: Path
    schemas: list[str]
    is_sample: bool


def safe_name(text: str) -> str:
    """Return a lowercase SQL-safe identifier (digits-first gets a `t_` prefix, empty is `t`)."""
    name = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not name:
        return "t"
    return f"t_{name}" if name[0].isdigit() else name


def default_root() -> Path:
    """Workspaces live next to the data snapshot, outside OneDrive (decision D3)."""
    return data_dir().parent / "demo-workspace"


def create(name: str, root: Path | None = None) -> Path:
    """Make and return the folder `root/<slug(name)>/`."""
    ws_dir = (root or default_root()) / safe_name(name)
    ws_dir.mkdir(parents=True, exist_ok=True)
    return ws_dir


def _is_under(path: Path, parent: Path) -> bool:
    return Path(path).resolve().is_relative_to(Path(parent).resolve())


def _unique_name(text: str, taken: set[str]) -> str:
    base = safe_name(text)
    name, count = base, 1
    while name in taken:
        count += 1
        name = f"{base}_{count}"
    taken.add(name)
    return name


def _parquet_columns(con: duckdb.DuckDBPyConnection, source: str) -> str:
    """Select list aliasing every Parquet column to a SQL-safe, de-duplicated name."""
    names = [row[0] for row in con.execute(
        "DESCRIBE SELECT * FROM read_parquet(?)", [source]).fetchall()]
    taken: set[str] = set()
    quoted = (name.replace('"', '""') for name in names)
    return ", ".join(f'"{name}" AS "{_unique_name(raw, taken)}"'
                     for name, raw in zip(quoted, names))


def load_files(ws_dir: Path, files: list[tuple[str, bytes]]) -> Workspace:
    """Load CSV/Parquet uploads as tables of schema `bronze` in `ws_dir/workspace.duckdb`."""
    ws_dir = Path(ws_dir)
    if _is_under(ws_dir, data_dir()):
        raise ValueError(f"{ws_dir} is inside the data snapshot; choose another folder.")
    for filename, _ in files:
        if Path(filename).suffix.lower() not in (".csv", ".parquet"):
            raise ValueError(f"{filename}: only .csv and .parquet files are supported.")
    ws_dir.mkdir(parents=True, exist_ok=True)
    target = ws_dir / BRONZE_FILE
    existed = target.exists()
    con = duckdb.connect(str(target))
    current = "the workspace database"
    failure = None
    try:
        con.execute("BEGIN TRANSACTION")
        con.execute(f'CREATE SCHEMA IF NOT EXISTS "{BRONZE_SCHEMA}"')
        taken = {row[0] for row in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = ?",
            [BRONZE_SCHEMA]).fetchall()}
        for filename, content in files:
            current = filename
            suffix = Path(filename).suffix.lower()
            table = _unique_name(Path(filename).stem, taken)
            with tempfile.TemporaryDirectory() as tmp:
                if not content.strip():
                    raise ValueError("file is empty")
                source = Path(tmp) / f"upload{suffix}"
                source.write_bytes(content)
                if suffix == ".csv":
                    reader, columns = "read_csv_auto(?, normalize_names=true)", "*"
                else:
                    reader = "read_parquet(?)"
                    columns = _parquet_columns(con, str(source))
                con.execute(f'CREATE TABLE "{BRONZE_SCHEMA}"."{table}" AS '
                            f"SELECT {columns} FROM {reader}", [str(source)])
        con.execute("COMMIT")
    except (duckdb.Error, ValueError, OSError) as err:
        failure = err
        with contextlib.suppress(duckdb.Error):
            con.execute("ROLLBACK")
    finally:
        con.close()
    if failure is not None:
        # All-or-nothing: no partial workspace after a corrupt or empty upload. The file is
        # removed only after the connection is closed (Windows keeps open files locked).
        if not existed:
            target.unlink(missing_ok=True)
            target.with_name(target.name + ".wal").unlink(missing_ok=True)
        raise ValueError(f"could not load {current}: {failure}") from failure
    return Workspace(root=ws_dir, db_path=target, schemas=[BRONZE_SCHEMA], is_sample=False)


def open_existing(path: Path) -> Workspace:
    """Describe an existing DuckDB file (opened read-only, never written to).

    The project snapshot opens as the sample. Any other file gets a workspace folder under
    `default_root()` (created on first write) for its review log and Silver previews, never the
    file's own folder, which could be `data/` or `results/`. A `workspace.duckdb` that is
    already inside a demo workspace keeps that workspace.
    """
    path = Path(path)
    if path.resolve() == db_path().resolve():
        return sample()
    con = db.connect(path)
    try:
        found = sorted(row[0] for row in con.execute(
            "SELECT DISTINCT table_schema FROM information_schema.tables "
            "WHERE table_schema NOT IN ('information_schema', 'pg_catalog')").fetchall())
    finally:
        con.close()
    if path.name == BRONZE_FILE and _is_under(path, default_root()):
        root = path.parent
    else:
        # the path hash keeps two files with the same name in separate review folders
        tag = hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:8]
        root = default_root() / f"{safe_name(path.stem)}_{tag}"
    if _is_under(root, data_dir()):
        raise ValueError(f"{root} is inside the data snapshot; set another workspace folder.")
    return Workspace(root=root, db_path=path, schemas=found, is_sample=False)


def sample() -> Workspace:
    """The project snapshot, restricted to the Problem 2 source schemas."""
    schemas = list(load_config("p2")["p2"]["source_schemas"])
    return Workspace(root=default_root() / "sample", db_path=db_path(), schemas=schemas,
                     is_sample=True)


def connect(ws: Workspace) -> duckdb.DuckDBPyConnection:
    """Open the workspace database read-only."""
    return db.connect(ws.db_path)


def bronze_profile(ws: Workspace, top_k: int) -> list[dict]:
    """Column profile rows (as `medrag_p3.bronze_profile`) limited to the workspace schemas."""
    con = connect(ws)
    try:
        rows = []
        for schema, table, column, ordinal in list_columns(con, frozenset(ws.schemas)):
            profile = profile_column(schema, table, column, top_k, con=con)
            validate_profile(profile, f"{schema}.{table}.{column}")
            rows.append(flatten(schema, table, column, ordinal, profile))
        return rows
    finally:
        con.close()
