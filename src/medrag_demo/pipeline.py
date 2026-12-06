"""The demo's ask pipeline: condition 4 (retrieve, plan SQL checks, run them, answer)."""

from __future__ import annotations

import copy
import time

from medrag.generation import load_prompt
from medrag.generation.llm import answer
from medrag.retrieval.base import Retriever, search_docs
from medrag.verify import checks
from medrag.verify.sql_tool import lock_down, run_sql
from medrag_demo import tools
from medrag_demo.workspace import Workspace, connect


def config_for(settings: dict, config: dict) -> dict:
    """A copy of `config` whose generation block carries the picked model settings.

    `llm.answer` and `checks.plan_queries` both read `model_settings(config)`, so this is how
    a backend choice (e.g. an Ollama model) reaches them.
    """
    out = copy.deepcopy(config)
    out["generation"]["model"] = settings["model"]
    out["generation"]["timeout_s"] = settings["timeout_s"]
    if "effort" in settings:
        out["generation"]["effort"] = settings["effort"]
    return out


def with_settings(backend, settings: dict):
    """Wrap `backend` so the picked settings (e.g. an Ollama `host`) survive the call."""
    def wrapped(system, user, schema, call_settings):
        return backend(system, user, schema, {**call_settings, **settings})
    return wrapped


def ask(question: str, ws: Workspace, retriever: Retriever, config: dict, backend,
        settings: dict) -> dict:
    """Answer `question` from the manuals, checked against the workspace data (C4 path)."""
    start = time.perf_counter()
    run_config = config_for(settings, config)
    backend = with_settings(backend, settings)
    out = {"passages": [], "sql": [], "answer": None, "citations": [], "abstained": None,
           "usage": {"input_tokens": 0, "output_tokens": 0}, "latency_s": 0.0, "error": None}
    found = search_docs(retriever, question, config["retrieval"]["k"])
    passages = [{"id": c["chunk_id"], "doc": c["doc"], "section": c["section"],
                 "text": c["text"]} for c in found["chunks"]]
    out["passages"] = passages
    con = connect(ws)
    try:
        lock_down(con)
        hints = tools.workspace_hints(con, ws.schemas, config["verify"]["max_hint_columns"])
        plan_prompt = load_prompt(config["verify"]["plan_prompt"])
        queries, plan = checks.plan_queries(question, passages, hints, run_config, plan_prompt,
                                            backend)
        extra = []
        if plan["error"]:
            out["error"] = f"verify plan: {plan['error']}"
        else:
            results = []

            def recording_sql(query, max_rows, timeout_s):
                results.append(run_sql(query, max_rows, timeout_s, con=con))
                return results[-1]

            extra, calls = checks.run_checks(queries, config, sql=recording_sql)
            out["sql"] = [{"query": call["input"]["sql"], "result": result}
                          for call, result in zip(calls, results)]
    finally:
        con.close()
    prompt = load_prompt(config["generation"]["prompt"])
    result = answer(question, passages + extra, run_config, prompt, backend)
    out.update(answer=result["answer"], citations=result["citations"],
               abstained=result["abstained"])
    out["usage"] = {key: (plan["usage"] or {}).get(key, 0) + (result["usage"] or {}).get(key, 0)
                    for key in ("input_tokens", "output_tokens")}
    if result["error"]:
        out["error"] = result["error"] if out["error"] is None else (
            f"{out['error']}; answer: {result['error']}")
    out["latency_s"] = round(time.perf_counter() - start, 3)
    return out
