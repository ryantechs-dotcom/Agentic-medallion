"""Tool runner for the demo: the shared agent tools pointed at a workspace.

`medrag.tools.call_tool` opens the project snapshot. The demo needs the same three tools
(`search_docs`, `run_sql`, `profile_column`) over the workspace retriever and database, still
behind the P2 source-only guard, so this module mirrors that dispatcher with a workspace
context instead of importing it.
"""

from __future__ import annotations

import copy

from medrag.retrieval.base import Retriever, search_docs
from medrag.tools import TOOL_NAMES
from medrag.verify import checks
from medrag.verify.profile import profile_column
from medrag.verify.sql_tool import lock_down, run_sql
from medrag_demo.workspace import Workspace, connect
from medrag_p2.tools import ToolCaller, make_caller

NO_TABLES = checks.NO_TABLES


def demo_p2(ws: Workspace, p2: dict) -> dict:
    """A copy of the P2 settings limited to the workspace's schemas.

    The sample shares its database with the OMOP answer key, so its blocked terms stay.
    An uploaded workspace holds nothing but the user's files, so nothing is blocked.
    """
    out = copy.deepcopy(p2)
    out["source_schemas"] = list(ws.schemas)
    if not ws.is_sample:
        out["blocked_sql_terms"] = []
    return out


def workspace_hints(con, schemas: list[str], max_columns: int) -> str:
    """`schema.table: col, col, ...` lines for every table in `schemas`."""
    catalog = checks.load_catalog(con)
    lines = []
    for (schema, table), columns in catalog.items():
        if schema not in schemas:
            continue
        more = f", ... ({len(columns) - max_columns} more)" if len(columns) > max_columns else ""
        lines.append(f"{schema}.{table}: {', '.join(columns[:max_columns])}{more}")
    return "\n".join(lines) or NO_TABLES


def make_raw_caller(ws: Workspace, retriever: Retriever, config: dict):
    """Unguarded dispatcher over the workspace retriever and database.

    Each SQL or profile call opens its own read-only, locked-down connection and closes it, so
    no file handle is held between calls (a re-upload can replace the workspace database).
    """
    def raw(name: str, args: dict) -> dict:
        if name == "search_docs":
            k = int(args.get("k") or config["retrieval"]["k"])
            filters = args.get("filters")
            out = search_docs(retriever, args["query"], k, filters)
            if not out["chunks"] and filters and filters.get("source"):
                # uploaded manuals have their own source label, so a corpus filter matches
                # nothing there; retry without it rather than hide the manuals
                rest = {key: value for key, value in filters.items() if key != "source"}
                out = search_docs(retriever, args["query"], k, rest or None)
            return out
        if name not in ("run_sql", "profile_column"):
            raise ValueError(f"unknown tool {name!r}; expected one of {TOOL_NAMES}")
        con = connect(ws)
        try:
            lock_down(con)
            if name == "run_sql":
                cap = config["verify"]["max_rows"]
                max_rows = min(int(args.get("max_rows") or cap), cap)
                return run_sql(args["sql"], max_rows, config["verify"]["timeout_s"], con=con)
            return profile_column(args["schema"], args["table"], args["column"],
                                  config["profile"]["top_k"], con=con)
        finally:
            con.close()
    return raw


def make_tool_caller(ws: Workspace, retriever: Retriever, config: dict, p2: dict) -> ToolCaller:
    """Guarded tool caller over the workspace; it holds no database connection between calls."""
    return make_caller(make_raw_caller(ws, retriever, config), demo_p2(ws, p2))
