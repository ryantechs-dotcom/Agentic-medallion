"""Demo model backends: Ollama completion shape, picker and model listing (no live server)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from medrag.generation import llm
from medrag_demo import backends
from medrag_p2 import agents

SETTINGS = {"model": "llama3.1:8b", "effort": "low", "timeout_s": 5, "max_turns": 1}
SCHEMA = llm.ANSWER_SCHEMA
CONFIG = {"generation": {"model": "m", "effort": "low", "timeout_s": 9, "max_turns": 2}}


class FakeClient:
    def __init__(self, content=None, error=None, prompt=10, evals=5):
        self.content, self.error, self.prompt, self.evals = content, error, prompt, evals
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(message=SimpleNamespace(content=self.content),
                               prompt_eval_count=self.prompt, eval_count=self.evals)


def use_client(monkeypatch, client):
    monkeypatch.setattr(backends, "make_client", lambda settings: client)


def test_ollama_valid_json(monkeypatch):
    client = FakeClient('{"answer": "x", "citations": [], "abstain": false}')
    use_client(monkeypatch, client)
    out = backends.ollama_complete("sys", "usr", SCHEMA, SETTINGS)
    assert out["data"]["answer"] == "x"
    assert out["usage"] == {"input_tokens": 10, "output_tokens": 5}
    assert out["error"] is None
    assert out["cost_usd"] == 0.0
    call = client.calls[0]
    assert call["model"] == "llama3.1:8b" and call["format"] == SCHEMA
    assert [m["role"] for m in call["messages"]] == ["system", "user"]


def test_ollama_bad_json_returns_error(monkeypatch):
    use_client(monkeypatch, FakeClient("not json"))
    out = backends.ollama_complete("sys", "usr", SCHEMA, SETTINGS)
    assert out["data"] is None
    assert "JSON" in out["error"]


def test_ollama_server_down_returns_error(monkeypatch):
    use_client(monkeypatch, FakeClient(error=ConnectionError("refused")))
    out = backends.ollama_complete("sys", "usr", SCHEMA, SETTINGS)
    assert out["data"] is None and out["error"]


def test_ollama_none_counts_and_non_object(monkeypatch):
    use_client(monkeypatch, FakeClient('{"answer": "x"}', prompt=None, evals=None))
    out = backends.ollama_complete("sys", "usr", SCHEMA, SETTINGS)
    assert out["usage"] == {"input_tokens": 0, "output_tokens": 0}
    use_client(monkeypatch, FakeClient("[1, 2]"))
    assert backends.ollama_complete("sys", "usr", SCHEMA, SETTINGS)["error"]


def test_ollama_models_empty_when_unavailable(monkeypatch):
    def boom(settings):
        raise ConnectionError("down")

    monkeypatch.setattr(backends, "make_client", boom)
    assert backends.ollama_models() == []


def test_ollama_models_lists_names(monkeypatch):
    client = SimpleNamespace(list=lambda: SimpleNamespace(
        models=[SimpleNamespace(model="a:1"), SimpleNamespace(model="b:2")]))
    monkeypatch.setattr(backends, "make_client", lambda settings: client)
    assert backends.ollama_models() == ["a:1", "b:2"]


def test_pick_offline_ask():
    assert backends.pick("offline", CONFIG, task="ask")[0] is llm.fake_complete


def test_pick_offline_map():
    assert backends.pick("offline", CONFIG, task="map")[0] is backends.offline_map_complete


def test_offline_map_complete_one_unmapped_spec_per_column():
    task = agents.table_task({"schema": "bronze", "table": "t", "n_rows": 2, "columns": [
        {"name": "id", "dtype": "BIGINT"}, {"name": "amount", "dtype": "DECIMAL(18,3)"}]})
    user = agents.render_user(task, [], 3)
    out = backends.offline_map_complete("sys", user, agents.step_schema("single"), {})
    assert out["error"] is None
    assert agents.check_step(out["data"], "single") is None
    specs = out["data"]["output"]["specs"]
    assert [s["source_column"] for s in specs] == ["id", "amount"]
    assert all(s["mapping_type"] == "not_mapped" and s["target_table"] is None
               and s["transform_rule"] == "" and s["confidence"] == 0.0 for s in specs)


def test_pick_claude_cli_uses_model_settings():
    backend, settings = backends.pick("claude_cli", CONFIG)
    assert backend is llm.claude_cli_complete
    assert settings == llm.model_settings(CONFIG)


def test_pick_ollama_sets_model():
    backend, settings = backends.pick("ollama", CONFIG, "llama3.1:8b")
    assert backend is backends.ollama_complete
    assert settings["model"] == "llama3.1:8b"


def test_pick_unknown_raises():
    with pytest.raises(ValueError):
        backends.pick("gpt", CONFIG)


def test_pick_ollama_without_model_raises():
    with pytest.raises(ValueError, match="pick an Ollama model"):
        backends.pick("ollama", CONFIG, None)


@pytest.mark.parametrize("line, name, dtype", [
    ("- id (BIGINT)", "id", "BIGINT"),
    ("- amount (DECIMAL(18,3))", "amount", "DECIMAL(18,3)"),
    ("- a (b) (INTEGER)", "a (b)", "INTEGER"),
    ("- a (b) (DECIMAL(9,2))", "a (b)", "DECIMAL(9,2)"),
    ("- n (DECIMAL(18,3)[])", "n", "DECIMAL(18,3)[]"),
    ("- tags (VARCHAR[])", "tags", "VARCHAR[]"),
])
def test_column_line_parses_names_with_brackets(line, name, dtype):
    assert backends.COLUMN_LINE.match(line).groups() == (name, dtype)
