"""Shared session logic for the demo pages: workspace, index, model picker, replay data."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import streamlit as st

from medrag.config import PROJECT_ROOT, load_config
from medrag.retrieval import load_chunks
from medrag_demo import backends, docs, replay, workspace
from medrag_demo.workspace import Workspace

OFFLINE = "offline"
SAMPLE_LABEL = "Use sample (MIMIC-IV demo v1.0)"


def guard(render) -> None:
    """Run a page body; any failure becomes one red line instead of a traceback."""
    try:
        render()
    except Exception as exc:  # plan-mandated: the demo must never show a traceback
        st.error(f"This page hit a problem: {type(exc).__name__}: {str(exc)[:200]}")


def ask_config() -> dict:
    return load_config("c4_rag_verify")


def map_config() -> dict:
    return load_config("p2")


def results_dir() -> Path:
    return PROJECT_ROOT / ask_config()["paths"]["results_dir"]


# --- workspace --------------------------------------------------------------------------------

def get_workspace() -> Workspace | None:
    return st.session_state.get("workspace")


def set_workspace(ws: Workspace | None) -> None:
    """Switch workspace and drop everything derived from the previous one."""
    st.session_state["workspace"] = ws
    for key in ("retriever", "index_note", "map_result", "specs", "reviews"):
        st.session_state.pop(key, None)


def use_sample() -> None:
    """Select the project snapshot as workspace, or explain why it is unavailable."""
    from medrag.config import db_path

    if not db_path().exists():
        st.info("The sample needs the project data snapshot (`data/project.duckdb`), which "
                "is not present here. Upload your own files instead, or unzip the snapshot.")
        return
    set_workspace(workspace.sample())


@st.cache_data(show_spinner=False)
def _profile(db_path: str, schemas: tuple[str, ...], top_k: int) -> list[dict]:
    ws = Workspace(root=Path(db_path).parent, db_path=Path(db_path), schemas=list(schemas),
                   is_sample=False)
    return workspace.bronze_profile(ws, top_k)


def cached_profile(ws: Workspace) -> list[dict]:
    """The Bronze column profile, cached on database path and schemas."""
    top_k = ask_config()["profile"]["top_k"]
    with st.spinner("Profiling columns (hundreds of columns take a moment on the sample)..."):
        return _profile(str(ws.db_path), tuple(ws.schemas), top_k)


def list_tables(ws: Workspace) -> list[tuple[str, str]]:
    """(schema, table) pairs of the workspace, from the database catalog."""
    con = workspace.connect(ws)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "ORDER BY 1, 2").fetchall()
    finally:
        con.close()
    return [(s, t) for s, t in rows if s in ws.schemas]


# --- model picker -----------------------------------------------------------------------------

@st.cache_data(ttl=30, show_spinner=False)
def _ollama_models() -> list[str]:
    return backends.ollama_models()


def current_model() -> tuple[str, str | None]:
    """The sidebar choice from session state; defaults to offline outside the full app."""
    return (st.session_state.get("model_choice", OFFLINE),
            st.session_state.get("ollama_model"))


def model_picker() -> tuple[str, str | None]:
    """Sidebar radio over MODEL_CHOICES plus an Ollama model select (hidden if none)."""
    installed = _ollama_models()
    choices = [c for c in backends.MODEL_CHOICES if c != "ollama" or installed]
    choice = st.radio("Model", choices, key="model_choice",
                      help="offline = replay on the sample, scripted stand-in on your files")
    ollama_model = None
    if installed:
        if choice == "ollama":
            ollama_model = st.selectbox("Ollama model", installed, key="ollama_model")
    else:
        st.caption("Ollama is disabled: no local models found (is `ollama serve` running?).")
    return choice, ollama_model


def backend_for(task: str) -> tuple:
    choice, ollama_model = current_model()
    config = map_config() if task == "map" else ask_config()
    return backends.pick(choice, config, ollama_model, task)


def replay_mode(ws: Workspace | None) -> bool:
    """Offline model on the sample = replay of the saved runs (no model call)."""
    return bool(ws and ws.is_sample and current_model()[0] == OFFLINE)


# --- index ------------------------------------------------------------------------------------

def chunk_key(chunks: list[dict], kind: str | None) -> str:
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(f"{chunk['chunk_id']}\0{chunk['text']}\0".encode())
    digest.update(str(kind).encode())
    return digest.hexdigest()


@st.cache_resource(show_spinner=False)
def _index(key: str, _chunks: list[dict], kind: str | None):
    return docs.build_index(_chunks, ask_config(), kind=kind)


def index_chunks(ws: Workspace) -> list[dict]:
    """Chunks to index: the project corpus for the sample, else the uploaded manuals."""
    config = ask_config()
    if ws.is_sample:
        return load_chunks(config)
    records = list(st.session_state.get("manual_records", []))
    if st.session_state.get("include_omop"):
        records += docs.omop_target_records(config)
    return docs.to_chunks(records, config["retrieval"]["max_chunk_tokens"])


def build_index(ws: Workspace) -> tuple[object, str | None]:
    """Build (or fetch from cache) the retriever; falls back to BM25 if embeddings fail."""
    chunks = index_chunks(ws)
    if not chunks:
        raise ValueError("no text to index: upload a manual (md, txt, pdf) or tick the "
                         "OMOP target spec on the Connect page")
    try:
        retriever = _index(chunk_key(chunks, None), chunks, None)
        note = None
    except Exception as exc:  # e.g. embedding model unavailable offline: BM25 still works
        retriever = _index(chunk_key(chunks, "bm25"), chunks, "bm25")
        note = (f"Hybrid index unavailable ({type(exc).__name__}); using BM25 keyword "
                "search only.")
    st.session_state["retriever"] = retriever
    st.session_state["index_note"] = note
    st.session_state["n_chunks"] = len(chunks)
    st.session_state["indexed_docs"] = sorted({c["doc"] for c in chunks})
    return retriever, note


# --- replay -----------------------------------------------------------------------------------

def replay_status() -> dict[str, bool]:
    return replay.available(results_dir())


@st.cache_data(show_spinner=False)
def replay_question_rows() -> list[dict]:
    return replay.replay_questions(results_dir(), ask_config())


def run_metrics() -> dict | None:
    path = results_dir() / replay.REPLAY_RUNS["ask"] / "metrics.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def replay_table_rows() -> dict[str, dict] | None:
    """Replayed P2 test tables with right/wrong marks; None when ground truth is missing."""
    from medrag_p2.run import load_ground_truth

    try:
        rows, _ = load_ground_truth(map_config()["p2"], real=True)
    except (OSError, PermissionError):
        return None
    test_rows = [r for r in rows if r.get("split") == "test"]
    return replay.replay_tables(results_dir(), test_rows)
