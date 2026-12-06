"""Streamlit AppTest checks for the demo app (no model, snapshot, network or results needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

from medrag.config import PROJECT_ROOT, load_config  # noqa: E402
from medrag_demo import backends, replay, state, workspace  # noqa: E402

DEMO = Path(__file__).resolve().parents[1] / "src" / "medrag_demo"
TIMEOUT = 60


def page(name: str) -> AppTest:
    return AppTest.from_file(str(DEMO / "pages" / name), default_timeout=TIMEOUT)


def test_app_offline_no_exceptions(monkeypatch):
    calls = []
    monkeypatch.setattr(backends, "make_client", lambda settings: calls.append(settings))
    monkeypatch.setattr(backends, "ollama_models", lambda: [])  # never reach a local server
    state._ollama_models.clear()
    at = AppTest.from_file(str(DEMO / "app.py"), default_timeout=TIMEOUT).run()
    assert not at.exception
    assert not at.error
    assert calls == []


def test_connect_page_upload_tmp_workspace(tmp_path):
    ws = workspace.load_files(tmp_path / "ws", [("patients.csv", b"id,gender\n1,F\n2,M\n")])
    at = page("1_connect.py")
    at.session_state["workspace"] = ws
    at.run()
    assert not at.exception
    assert not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Tables"] == "1"
    assert metrics["Columns"] == "2"


def test_review_page_without_specs_shows_hint():
    at = page("4_review.py").run()
    assert not at.exception
    assert any("Run the mapping agent first" in info.value for info in at.info)


@pytest.mark.parametrize("name", ["2_rag.py", "3_map.py"])
def test_pages_without_workspace_show_hint(name):
    at = page(name).run()
    assert not at.exception
    assert not at.error
    assert at.info


def test_use_omop_survives_page_switch(tmp_path):
    ws = workspace.load_files(tmp_path / "ws", [("patients.csv", b"id\n1\n")])
    at = page("1_connect.py")
    at.session_state["workspace"] = ws
    at.run()
    at.checkbox(key="include_omop").check().run()
    assert at.session_state[state.USE_OMOP] is True


def test_profile_cache_follows_database_changes(tmp_path):
    root = tmp_path / "ws"
    first = workspace.load_files(root, [("a.csv", b"id\n1\n")])
    assert {row["table"] for row in state._profile(
        str(first.db_path), tuple(first.schemas), 3, *_stat(first))} == {"a"}
    second = workspace.load_files(root, [("b.csv", b"id\n1\n")])
    tables = {row["table"] for row in state._profile(
        str(second.db_path), tuple(second.schemas), 3, *_stat(second))}
    assert tables == {"a", "b"}


def _stat(ws):
    info = ws.db_path.stat()
    return info.st_mtime_ns, info.st_size


def test_new_specs_clear_old_review_outcomes():
    at = AppTest.from_function(_specs_script, default_timeout=TIMEOUT)
    at.run()
    assert not at.exception
    assert at.session_state["reviews"] == {"x": 1}
    at.session_state["swap"] = True
    at.run()
    assert not at.exception
    assert "reviews" not in at.session_state


def _specs_script():
    import streamlit as st

    from medrag_demo import state

    spec = {"spec_id": "t.c", "n": 1}
    if st.session_state.get("swap"):
        state.set_specs([{**spec, "n": 2}], "live:t")
    else:
        state.set_specs([spec], "live:t")
        st.session_state["reviews"] = {"x": 1}


def test_set_workspace_clears_derived_state(tmp_path):
    at = AppTest.from_function(_clear_script, default_timeout=TIMEOUT)
    at.run()
    assert not at.exception
    assert at.session_state["left"] == []


def _clear_script():
    import streamlit as st

    from medrag_demo import state

    for key in state.DERIVED_KEYS:
        st.session_state[key] = 1
    state.set_workspace(None)
    st.session_state["left"] = [k for k in state.DERIVED_KEYS if k in st.session_state]


def test_use_sample_again_keeps_derived_state():
    at = AppTest.from_function(_resample_script, default_timeout=TIMEOUT)
    at.run()
    assert not at.exception
    assert at.session_state["specs"] == ["kept"]


def _resample_script():
    import streamlit as st

    from medrag_demo import state, workspace

    st.session_state["workspace"] = workspace.sample()
    st.session_state["specs"] = ["kept"]
    state.use_sample()


def test_use_omop_checkbox_restored_after_page_round_trip(tmp_path):
    ws = workspace.load_files(tmp_path / "ws", [("patients.csv", b"id\n1\n")])
    at = page("1_connect.py")
    at.session_state["workspace"] = ws
    at.session_state[state.USE_OMOP] = True  # set earlier; the widget key is gone
    at.run()
    assert not at.exception
    assert at.checkbox(key="include_omop").value is True
    assert at.session_state[state.USE_OMOP] is True


def test_rag_page_shows_skips_before_an_index_exists(tmp_path):
    ws = workspace.load_files(tmp_path / "ws", [("patients.csv", b"id\n1\n")])
    at = page("2_rag.py")
    at.session_state["workspace"] = ws
    at.session_state[state.MANUAL_SKIPS] = ["no extractable text in blank.pdf"]
    at.run()
    assert not at.exception
    assert [w.value for w in at.warning] == ["no extractable text in blank.pdf"]


def test_sample_replay_pages_2_and_3(snapshot_required):
    if not all(replay.available(state.results_dir()).values()):
        pytest.skip("saved replay runs not present")
    if not (PROJECT_ROOT / load_config("p2")["p2"]["ground_truth"]).is_file():
        pytest.skip("frozen P2 ground truth not present")
    at = page("2_rag.py")
    at.session_state["workspace"] = workspace.sample()
    at.run()
    assert not at.exception and not at.error
    # options are question dicts, so pick one by value (select_index passes its label)
    second = replay.replay_questions(state.results_dir(), state.ask_config())[1]
    at.selectbox[0].set_value(second).run()
    assert not at.exception and not at.error
    assert any(second["question"] in md.value for md in at.markdown)
    assert any("Gold answer" in md.value for md in at.markdown)
    at = page("3_map.py")
    at.session_state["workspace"] = workspace.sample()
    at.run()
    assert not at.exception and not at.error
    for table in at.selectbox[0].options:
        at.selectbox[0].select(table).run()
        assert not at.exception and not at.error
        assert list(at.dataframe[0].value.columns[:2]) == ["column", "grade"]
    assert any("metrics.json: strict precision" in c.value for c in at.caption)
