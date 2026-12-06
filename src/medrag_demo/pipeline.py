"""The demo's pipeline: ask (condition 4) and map a table / review specs into Silver."""

from __future__ import annotations

import copy
import csv
import hashlib
import time

import medrag_p2
from medrag.evaluation.runner import append_jsonl
from medrag.generation import load_prompt
from medrag.generation.llm import answer, model_settings
from medrag.retrieval.base import Retriever, search_docs
from medrag.verify import checks
from medrag.verify.sql_tool import lock_down, run_sql
from medrag_p2 import agents, decision_card, run as p2_run
from medrag_demo import PROMPT_DIR, tools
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
    # No connection is held during the model calls: one for the hints, one for the checks.
    con = connect(ws)
    try:
        hints = tools.workspace_hints(con, ws.schemas, config["verify"]["max_hint_columns"])
    finally:
        con.close()
    plan_prompt = load_prompt(config["verify"]["plan_prompt"])
    queries, plan = checks.plan_queries(question, passages, hints, run_config, plan_prompt,
                                        backend)
    extra = []
    if plan["error"]:
        out["error"] = f"verify plan: {plan['error']}"
    else:
        results = []
        con = connect(ws)
        try:
            lock_down(con)

            def recording_sql(query, max_rows, timeout_s):
                results.append(run_sql(query, max_rows, timeout_s, con=con))
                return results[-1]

            extra, calls = checks.run_checks(queries, config, sql=recording_sql)
        finally:
            con.close()
        out["sql"] = [{"query": call["input"]["sql"], "result": result}
                      for call, result in zip(calls, results)]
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


def demo_prompts(source_description: str, schemas: list[str],
                 is_sample: bool = False) -> dict:
    """Prompts for the mapping agent; the sample keeps the frozen `base_v2` unchanged."""
    if is_sample:
        base = load_prompt("base_v2", medrag_p2.PROMPT_DIR)
    else:
        base = load_prompt("base_demo_v1", PROMPT_DIR)
        # str.replace, not str.format: the prompt text contains JSON braces
        base["text"] = (base["text"].replace("{source_description}", source_description)
                        .replace("{schemas}", ", ".join(schemas)))
    return {"base": base, "single": load_prompt("single_v1", medrag_p2.PROMPT_DIR)}


def map_table(ws: Workspace, table: str, schema: str, retriever: Retriever, config: dict,
              backend, settings: dict, source_description: str) -> dict:
    """Propose OMOP specs for every column of `schema.table` with the single agent."""
    con = connect(ws)
    try:
        description = p2_run.describe_table(con, schema, table)
    finally:
        con.close()
    prompts = demo_prompts(source_description, ws.schemas, ws.is_sample)
    caller = tools.make_tool_caller(ws, retriever, config, config["p2"])
    start = time.perf_counter()
    result = agents.run_single(description, prompts, with_settings(backend, settings),
                               model_settings(config_for(settings, config)), caller,
                               config["p2"])
    result["latency_s"] = round(time.perf_counter() - start, 3)
    # run_single reports a `warnings` list; pages read one `warning` string
    result["warning"] = "; ".join(result["warnings"]) or None
    return result


def card_for(spec: dict, qid: str) -> dict:
    """A decision card for a single-agent spec (it has no verifier history)."""
    return {"spec_id": spec["spec_id"], "qid": qid, "mock": False, "spec": spec,
            "first_proposal": None, "verdicts": []}


def card_text(spec: dict, qid: str, impact: dict | None = None) -> str:
    """The decision card as text, so pages need not import medrag_p2."""
    return decision_card.render_card(card_for(spec, qid), impact)


def write_silver(ws: Workspace, spec_id: str, rule: str, applied: dict) -> str:
    """Write the approved rule's preview rows to `<workspace>/silver/<spec_id>__<hash>.csv`.

    The rule's hash is in the name, so approving the same spec again with another rule keeps
    the earlier preview that the earlier decision line points at.
    """
    out = ws.root / "silver"
    out.mkdir(parents=True, exist_ok=True)
    tag = hashlib.sha256(rule.encode()).hexdigest()[:8]
    path = out / f"{spec_id}__{tag}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["source_value", "n", "silver_value"])
        writer.writeheader()
        writer.writerows(applied["rows"])
    return path.name


def review(ws: Workspace, spec: dict, action: str, reviewer: str, rule: str | None,
           source: str | None = None) -> dict:
    """Record a reviewer's decision; an approved executable rule also writes its Silver CSV.

    Returns {"decision", "applied"}. A rule that cannot run gives decision None (nothing is
    logged or written) so the page can show the reason and offer edit or reject. `source` is
    the run folder of a replayed spec (default: the workspace name). A replay `grade` is
    display-only and is not logged with the spec.
    """
    spec = {key: value for key, value in spec.items() if key != "grade"}
    qid = f"{spec['source_schema']}.{spec['source_table']}"
    card = card_for(spec, qid)
    applied = None
    if action == "approve":
        used_rule = rule or spec["transform_rule"]
        con = connect(ws)
        try:
            applied = decision_card.apply_rule(con, spec, used_rule)
        finally:
            con.close()
        if not applied["executable"]:
            return {"decision": None, "applied": applied}
    decision = decision_card.decide(card, action, reviewer, rule, applied=applied,
                                    source=source or ws.root.name)
    if applied is not None:
        # written before the decision line, which names it
        decision["preview_csv"] = write_silver(ws, spec["spec_id"], used_rule, applied)
    ws.root.mkdir(parents=True, exist_ok=True)
    append_jsonl(ws.root / "decisions.jsonl", decision)
    return {"decision": decision, "applied": applied}
