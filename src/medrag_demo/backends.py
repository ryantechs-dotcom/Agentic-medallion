"""Model backends for the demo: Claude Code, a local Ollama model, or an offline fake.

Every backend has the signature of `medrag.generation.llm.Backend` and returns the completion
dict described in that module's docstring. `ollama` is imported lazily, so this module loads
(and the offline and Claude Code choices work) when the package is not installed.
"""

from __future__ import annotations

import json
import re

from medrag.generation import llm
from medrag.generation.llm import Backend

MODEL_CHOICES = ("offline", "claude_cli", "ollama")
RESULTS_CAVEAT = (
    "Measured results (report 3.1, 3.2) are for claude-opus-5-5 on MIMIC/OMOP only; other "
    "models and other data are not evaluated."
)
# A column line of `medrag_p2.agents.table_task`: "- name (dtype)"
# The name is greedy (it may contain " ("); the type may hold one level of parentheses and
# array suffixes, as in DECIMAL(18,3) or DECIMAL(18,3)[].
COLUMN_LINE = re.compile(r"^- (.+) \(([A-Za-z][^()]*(?:\([^()]*\))?(?:\[\d*\])*)\)$")
CLOUD_NOTICE = (
    "Claude Code sends the question, passages and SQL results to Anthropic. Check your "
    "data-use agreement before using it on non-public data (report 4.1)."
)


def make_client(settings: dict):
    """An Ollama client for `settings` (tests replace this function)."""
    import ollama

    return ollama.Client(host=settings.get("host"), timeout=settings["timeout_s"])


def ollama_models() -> list[str]:
    """Names of the locally installed Ollama models; [] if Ollama is missing or not running."""
    try:
        client = make_client({"timeout_s": 3})
        return [m.model for m in client.list().models]
    except Exception:  # missing package, server down or timeout: the picker just hides Ollama
        return []


def ollama_complete(system: str, user: str, schema: dict, settings: dict) -> dict:
    """Backend `ollama`: one local chat call with schema-constrained JSON; never raises."""
    usage = {"input_tokens": 0, "output_tokens": 0}
    result = {"data": None, "usage": usage, "model": settings["model"], "cost_usd": 0.0,
              "error": None}
    try:
        response = make_client(settings).chat(
            model=settings["model"],
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            format=schema)
        usage["input_tokens"] = response.prompt_eval_count or 0
        usage["output_tokens"] = response.eval_count or 0
        content = response.message.content
    except Exception as exc:  # connection error, missing model, timeout: report, don't raise
        result["error"] = f"Ollama call failed: {type(exc).__name__}: {str(exc)[:300]}"
        return result
    try:
        data = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        result["error"] = f"Ollama reply is not valid JSON: {str(content)[:200]!r}"
        return result
    if not isinstance(data, dict):
        result["error"] = "Ollama reply is not a JSON object"
        return result
    result["data"] = data
    return result


def offline_map_complete(system: str, user: str, schema: dict, settings: dict) -> dict:
    """Backend for offline mapping (no model call): finish at once with one placeholder spec
    per column of the table in the task, unmapped with an empty rule, so the reviewer can type
    a rule on page 4 and see the Silver preview."""
    key = next(iter(schema["properties"]["output"]["properties"]))
    task = user.split("\n\n", 1)[0]  # agents.render_user puts the task first
    columns = [match.group(1) for match in map(COLUMN_LINE.match, task.splitlines()) if match]
    specs = [{"source_column": column, "target_table": None, "target_field": None,
              "mapping_type": "not_mapped", "target_type": None, "transform_rule": "",
              "evidence": [], "confidence": 0.0} for column in columns]
    return {"data": {"action": "finish", "tool": "", "tool_input_json": "",
                     "output": {key: specs if key == "specs" else []}},
            "usage": {"input_tokens": 0, "output_tokens": 0}, "model": "offline",
            "cost_usd": 0.0, "error": None}


def pick(choice: str, config: dict, ollama_model: str | None = None,
         task: str = "ask") -> tuple[Backend, dict]:
    """The (backend, settings) pair for a UI choice; settings have the `model_settings` shape."""
    if choice == "offline":
        backend = offline_map_complete if task == "map" else llm.fake_complete
        return backend, llm.model_settings(config)
    if choice == "claude_cli":
        return llm.claude_cli_complete, llm.model_settings(config)
    if choice == "ollama":
        if not ollama_model:
            raise ValueError("pick an Ollama model")
        settings = llm.model_settings(config)
        settings["model"] = ollama_model
        return ollama_complete, settings
    raise ValueError(f"unknown model choice {choice!r}; expected one of {MODEL_CHOICES}")
